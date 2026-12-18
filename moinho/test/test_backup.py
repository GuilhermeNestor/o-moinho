"""Testes de backup (herdados da 0.10.0)."""
# pylint: disable=wildcard-import,unused-wildcard-import,missing-function-docstring
from moinho.test.apoio import *  # noqa: F401,F403


class TestesBackup(Base):
    """backup"""

    def test_backup(self):
        alvo = backup.fazer_backup(agora_mesmo=True)
        con = sqlite3.connect(alvo)
        n = con.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0]
        con.close()
        self.assertGreater(n, 5)
