from pathlib import Path

from backup_vault.cli import main


def test_cli_full_flow(tmp_path: Path, capsys):
    src = tmp_path / "src"
    src.mkdir()
    (src / "x.txt").write_text("data", encoding="utf-8")
    vault = str(tmp_path / "vault")

    assert main(["--vault", vault, "init"]) == 0
    assert main(["--vault", vault, "snapshot", str(src), "--label", "one"]) == 0
    assert main(["--vault", vault, "list"]) == 0
    out = capsys.readouterr().out
    assert "one" in out

    assert main(["--vault", vault, "stats"]) == 0
    out = capsys.readouterr().out
    assert '"snapshots": 1' in out


def test_cli_missing_vault_errors(tmp_path: Path):
    assert main(["--vault", str(tmp_path / "nope"), "list"]) == 2
