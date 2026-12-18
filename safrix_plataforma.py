"""Plataforma em nuvem para vários clientes (grupos usineiros).

- Isolamento: cada cliente só enxerga os próprios dados. Todo acesso passa
  por uma `Sessao`, que já carrega o cliente e o papel do usuário; não há
  consulta sem o filtro do cliente.
- Papéis: admin (tudo, inclusive usuários e LGPD), analista (carrega dados
  e roda o Safrix) e leitor (só consulta).
- LGPD: dados pessoais são minimizados e pseudonimizados antes de gravar
  (safrix_lgpd); conjuntos vencidos são apagados por `aplicar_retencao`.
- Criptografia em repouso: se a variável SAFRIX_CHAVE_MESTRA (chave
  Fernet) estiver definida, os conjuntos de dados são gravados cifrados.
- Trilha de auditoria encadeada por hash: cada evento guarda o hash do
  anterior; apagar ou alterar um evento quebra a corrente, e
  `verificar_trilha` aponta onde. O banco também bloqueia UPDATE e DELETE.

Armazenamento: SQLite, suficiente para o piloto. Em produção, o mesmo
desenho vai para PostgreSQL com segurança por linha (row-level security)
e o segredo de cada cliente num cofre de chaves (KMS).
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from safrix import __version__
import safrix_lgpd as lgpd
from safrix_conectores import ResultadoExtracao

PAPEIS = {
    "admin": {"ler", "carregar", "executar", "gerir_usuarios", "lgpd"},
    "analista": {"ler", "carregar", "executar"},
    "leitor": {"ler"},
}

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS clientes (
  id TEXT PRIMARY KEY, nome TEXT NOT NULL, dominio_email TEXT UNIQUE,
  segredo TEXT NOT NULL, retencao_dias INTEGER NOT NULL DEFAULT 730, criado_em TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS usuarios (
  email TEXT PRIMARY KEY, nome TEXT, criado_em TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS vinculos (
  email TEXT NOT NULL, cliente_id TEXT NOT NULL, papel TEXT NOT NULL,
  PRIMARY KEY (email, cliente_id));
CREATE TABLE IF NOT EXISTS conjuntos (
  id INTEGER PRIMARY KEY AUTOINCREMENT, cliente_id TEXT NOT NULL, nome TEXT NOT NULL,
  sistema TEXT, criado_em TEXT NOT NULL, sha256 TEXT NOT NULL, cifrado INTEGER NOT NULL,
  conteudo BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS execucoes (
  id INTEGER PRIMARY KEY AUTOINCREMENT, cliente_id TEXT NOT NULL, tipo TEXT NOT NULL,
  conjunto_id INTEGER, usuario TEXT NOT NULL, criado_em TEXT NOT NULL,
  versao TEXT NOT NULL, resumo TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS trilha (
  id INTEGER PRIMARY KEY AUTOINCREMENT, cliente_id TEXT NOT NULL, momento TEXT NOT NULL,
  usuario TEXT NOT NULL, acao TEXT NOT NULL, detalhe TEXT NOT NULL,
  hash_anterior TEXT NOT NULL, hash TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS trilha_sem_update BEFORE UPDATE ON trilha
  BEGIN SELECT RAISE(ABORT, 'trilha de auditoria não pode ser alterada'); END;
CREATE TRIGGER IF NOT EXISTS trilha_sem_delete BEFORE DELETE ON trilha
  BEGIN SELECT RAISE(ABORT, 'trilha de auditoria não pode ser apagada'); END;
"""

GENESE = "0" * 64


class AcessoNegado(PermissionError):
    pass


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _hash_evento(anterior: str, cliente_id: str, momento: str, usuario: str, acao: str, detalhe: str) -> str:
    texto = json.dumps([anterior, cliente_id, momento, usuario, acao, detalhe], ensure_ascii=False)
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def _cifrador():
    chave = os.environ.get("SAFRIX_CHAVE_MESTRA")
    if not chave:
        return None
    from cryptography.fernet import Fernet
    return Fernet(chave.encode())


class Plataforma:
    def __init__(self, caminho_db: str = "safrix.db"):
        self.caminho = caminho_db
        with closing(self._con()) as con:
            con.executescript(_ESQUEMA)

    def _con(self):
        con = sqlite3.connect(self.caminho, timeout=10)
        con.row_factory = sqlite3.Row
        return con

    # ---------------- administração (feita pela equipe Safrix) ----------------
    def criar_cliente(self, cliente_id: str, nome: str, dominio_email: str | None = None,
                      retencao_dias: int = 730) -> None:
        with closing(self._con()) as con, con:
            con.execute("INSERT INTO clientes VALUES (?,?,?,?,?,?)",
                        (cliente_id, nome, dominio_email, secrets.token_hex(32), retencao_dias, _agora()))
        self._registrar(cliente_id, "sistema", "cliente_criado", {"nome": nome, "dominio": dominio_email})

    def vincular(self, email: str, cliente_id: str, papel: str, nome: str | None = None,
                 por: str = "sistema") -> None:
        if papel not in PAPEIS:
            raise ValueError(f"papel inválido: {papel}")
        email = email.strip().lower()
        with closing(self._con()) as con, con:
            con.execute("INSERT OR IGNORE INTO usuarios VALUES (?,?,?)", (email, nome, _agora()))
            con.execute("INSERT OR REPLACE INTO vinculos VALUES (?,?,?)", (email, cliente_id, papel))
        self._registrar(cliente_id, por, "usuario_vinculado", {"email": email, "papel": papel})

    def clientes_do_usuario(self, email: str) -> list[dict]:
        with closing(self._con()) as con:
            rows = con.execute("SELECT c.id, c.nome, v.papel FROM vinculos v JOIN clientes c ON c.id=v.cliente_id "
                               "WHERE v.email=?", (email.strip().lower(),)).fetchall()
        return [dict(r) for r in rows]

    def cliente_por_dominio(self, email: str) -> str | None:
        dominio = email.strip().lower().rsplit("@", 1)[-1]
        with closing(self._con()) as con:
            r = con.execute("SELECT id FROM clientes WHERE dominio_email=?", (dominio,)).fetchone()
        return r["id"] if r else None

    def abrir_sessao(self, email: str, cliente_id: str) -> "Sessao":
        email = email.strip().lower()
        with closing(self._con()) as con:
            r = con.execute("SELECT papel FROM vinculos WHERE email=? AND cliente_id=?", (email, cliente_id)).fetchone()
        if not r:
            self._registrar(cliente_id, email, "acesso_negado", {"motivo": "sem vínculo"})
            raise AcessoNegado(f"{email} não tem acesso ao cliente {cliente_id}")
        self._registrar(cliente_id, email, "login", {"papel": r["papel"]})
        return Sessao(self, email, cliente_id, r["papel"])

    # ---------------- trilha de auditoria ----------------
    def _registrar(self, cliente_id: str, usuario: str, acao: str, detalhe: dict) -> str:
        det = json.dumps(detalhe, ensure_ascii=False, sort_keys=True, default=str)
        with closing(self._con()) as con, con:
            con.execute("BEGIN IMMEDIATE")
            r = con.execute("SELECT hash FROM trilha WHERE cliente_id=? ORDER BY id DESC LIMIT 1",
                            (cliente_id,)).fetchone()
            anterior = r["hash"] if r else GENESE
            momento = _agora()
            h = _hash_evento(anterior, cliente_id, momento, usuario, acao, det)
            con.execute("INSERT INTO trilha (cliente_id, momento, usuario, acao, detalhe, hash_anterior, hash) "
                        "VALUES (?,?,?,?,?,?,?)", (cliente_id, momento, usuario, acao, det, anterior, h))
        return h

    def verificar_trilha(self, cliente_id: str) -> tuple[bool, int | None]:
        """(True, None) se a corrente está íntegra; senão (False, id do primeiro evento quebrado)."""
        with closing(self._con()) as con:
            rows = con.execute("SELECT * FROM trilha WHERE cliente_id=? ORDER BY id", (cliente_id,)).fetchall()
        anterior = GENESE
        for r in rows:
            esperado = _hash_evento(anterior, r["cliente_id"], r["momento"], r["usuario"], r["acao"], r["detalhe"])
            if r["hash_anterior"] != anterior or r["hash"] != esperado:
                return False, r["id"]
            anterior = r["hash"]
        return True, None

    # ---------------- retenção ----------------
    def aplicar_retencao(self, agora: datetime | None = None) -> dict[str, int]:
        agora = agora or datetime.now(timezone.utc)
        apagados = {}
        with closing(self._con()) as con:
            clientes = con.execute("SELECT id, retencao_dias FROM clientes").fetchall()
        for c in clientes:
            limite = (agora - timedelta(days=c["retencao_dias"])).isoformat(timespec="seconds")
            with closing(self._con()) as con, con:
                n = con.execute("DELETE FROM conjuntos WHERE cliente_id=? AND criado_em < ?",
                                (c["id"], limite)).rowcount
            if n:
                self._registrar(c["id"], "sistema", "retencao_aplicada", {"conjuntos_apagados": n})
            apagados[c["id"]] = n
        return apagados


@dataclass
class Sessao:
    plataforma: Plataforma
    email: str
    cliente_id: str
    papel: str

    def _exigir(self, permissao: str):
        if permissao not in PAPEIS[self.papel]:
            self.plataforma._registrar(self.cliente_id, self.email, "acesso_negado", {"permissao": permissao})
            raise AcessoNegado(f"o papel '{self.papel}' não permite '{permissao}'")

    def _segredo(self) -> bytes:
        with closing(self.plataforma._con()) as con:
            r = con.execute("SELECT segredo FROM clientes WHERE id=?", (self.cliente_id,)).fetchone()
        return bytes.fromhex(r["segredo"])

    # ---------------- dados ----------------
    def salvar_conjunto(self, nome: str, ext: ResultadoExtracao) -> int:
        """Grava um conjunto do MDU, já com a LGPD aplicada. Devolve o id."""
        self._exigir("carregar")
        protegido = lgpd.proteger(ext, self._segredo())
        falhas = lgpd.verificar_sem_dado_pessoal(protegido.dados)
        if falhas:
            raise RuntimeError("dado pessoal em claro após proteção: " + "; ".join(falhas[:3]))
        corpo = json.dumps({"sistema": protegido.sistema, "dados": protegido.dados},
                           ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
        sha = hashlib.sha256(corpo).hexdigest()
        cif = _cifrador()
        conteudo = cif.encrypt(corpo) if cif else corpo
        with closing(self.plataforma._con()) as con, con:
            cur = con.execute("INSERT INTO conjuntos (cliente_id, nome, sistema, criado_em, sha256, cifrado, conteudo) "
                              "VALUES (?,?,?,?,?,?,?)",
                              (self.cliente_id, nome, protegido.sistema, _agora(), sha, int(bool(cif)), conteudo))
            cid = cur.lastrowid
        self.plataforma._registrar(self.cliente_id, self.email, "conjunto_carregado",
                                   {"id": cid, "nome": nome, "sistema": protegido.sistema, "sha256": sha,
                                    "registros": {k: len(v) for k, v in protegido.dados.items()},
                                    "problemas_graves": len(ext.graves)})
        return cid

    def listar_conjuntos(self) -> list[dict]:
        self._exigir("ler")
        with closing(self.plataforma._con()) as con:
            rows = con.execute("SELECT id, nome, sistema, criado_em, sha256, cifrado FROM conjuntos "
                               "WHERE cliente_id=? ORDER BY id DESC", (self.cliente_id,)).fetchall()
        return [dict(r) for r in rows]

    def carregar_conjunto(self, conjunto_id: int) -> ResultadoExtracao:
        self._exigir("ler")
        with closing(self.plataforma._con()) as con:
            r = con.execute("SELECT * FROM conjuntos WHERE id=? AND cliente_id=?",
                            (conjunto_id, self.cliente_id)).fetchone()
        if not r:
            raise AcessoNegado("conjunto inexistente para este cliente")
        corpo = r["conteudo"]
        if r["cifrado"]:
            cif = _cifrador()
            if cif is None:
                raise RuntimeError("conjunto cifrado e SAFRIX_CHAVE_MESTRA não definida")
            corpo = cif.decrypt(corpo)
        if hashlib.sha256(corpo).hexdigest() != r["sha256"]:
            raise RuntimeError("conjunto adulterado: hash não confere")
        d = json.loads(corpo)
        self.plataforma._registrar(self.cliente_id, self.email, "conjunto_lido", {"id": conjunto_id})
        return ResultadoExtracao(d["sistema"], d["dados"], [])

    def registrar_execucao(self, tipo: str, conjunto_id: int | None, resumo: dict) -> int:
        self._exigir("executar")
        txt = json.dumps(resumo, ensure_ascii=False, sort_keys=True, default=str)
        with closing(self.plataforma._con()) as con, con:
            cur = con.execute("INSERT INTO execucoes (cliente_id, tipo, conjunto_id, usuario, criado_em, versao, resumo) "
                              "VALUES (?,?,?,?,?,?,?)",
                              (self.cliente_id, tipo, conjunto_id, self.email, _agora(), __version__, txt))
            eid = cur.lastrowid
        self.plataforma._registrar(self.cliente_id, self.email, "execucao",
                                   {"id": eid, "tipo": tipo, "conjunto": conjunto_id,
                                    "sha256_resumo": hashlib.sha256(txt.encode()).hexdigest()})
        return eid

    def listar_execucoes(self, tipos: tuple[str, ...] | None = None, limite: int = 2000) -> list[dict]:
        """Execuções do cliente (mais recentes primeiro), com o resumo já decodificado."""
        self._exigir("ler")
        sql = "SELECT id, tipo, conjunto_id, usuario, criado_em, versao, resumo FROM execucoes WHERE cliente_id=?"
        args: list = [self.cliente_id]
        if tipos:
            sql += " AND tipo IN (%s)" % ",".join("?" * len(tipos))
            args += list(tipos)
        with closing(self.plataforma._con()) as con:
            rows = con.execute(sql + " ORDER BY id DESC LIMIT ?", (*args, limite)).fetchall()
        return [{**dict(r), "resumo": json.loads(r["resumo"])} for r in rows]

    def trilha(self, limite: int = 200) -> list[dict]:
        self._exigir("ler")
        with closing(self.plataforma._con()) as con:
            rows = con.execute("SELECT id, momento, usuario, acao, detalhe, hash FROM trilha WHERE cliente_id=? "
                               "ORDER BY id DESC LIMIT ?", (self.cliente_id, limite)).fetchall()
        return [dict(r) for r in rows]

    # ---------------- LGPD: direitos do titular ----------------
    def titular_localizar(self, identificador: str) -> dict[int, list]:
        self._exigir("lgpd")
        seg = self._segredo()
        achados = {}
        for c in self.listar_conjuntos():
            ext = self.carregar_conjunto(c["id"])
            loc = lgpd.localizar_titular(ext.dados, identificador, seg)
            if loc:
                achados[c["id"]] = loc
        self.plataforma._registrar(self.cliente_id, self.email, "titular_consulta",
                                   {"pseudonimo": lgpd.pseudonimo(identificador, seg),
                                    "conjuntos": list(achados)})
        return achados

    def titular_eliminar(self, identificador: str) -> int:
        """Desvincula a pessoa de todos os conjuntos do cliente. Devolve quantos campos mudaram."""
        self._exigir("lgpd")
        seg = self._segredo()
        total = 0
        for c in self.listar_conjuntos():
            ext = self.carregar_conjunto(c["id"])
            novos, n = lgpd.eliminar_titular(ext.dados, identificador, seg)
            if not n:
                continue
            corpo = json.dumps({"sistema": ext.sistema, "dados": novos}, ensure_ascii=False,
                               sort_keys=True, default=str).encode("utf-8")
            cif = _cifrador()
            with closing(self.plataforma._con()) as con, con:
                con.execute("UPDATE conjuntos SET conteudo=?, sha256=?, cifrado=? WHERE id=? AND cliente_id=?",
                            (cif.encrypt(corpo) if cif else corpo, hashlib.sha256(corpo).hexdigest(),
                             int(bool(cif)), c["id"], self.cliente_id))
            total += n
        self.plataforma._registrar(self.cliente_id, self.email, "titular_eliminado",
                                   {"pseudonimo": lgpd.pseudonimo(identificador, seg), "campos": total})
        return total
