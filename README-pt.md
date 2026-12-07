# backup-vault

**Backups locais incrementais e endereçados por conteúdo, com restauração verificada — Python puro, zero dependências.**

O `backup-vault` tira snapshots de uma pasta para um *cofre* (vault). Cada arquivo é
guardado uma única vez, endereçado pelo seu hash SHA-256. Um segundo snapshot de uma
árvore quase inalterada custa quase nada: arquivos iguais apontam para objetos que já
existem. A restauração é verificada — um objeto corrompido ou ausente bloqueia a
restauração em vez de gerar dados ruins em silêncio.

> 🇬🇧 English version: [README.md](README.md)

## Recursos

- **Armazenamento endereçado por conteúdo** — arquivos em `objects/<aa>/<sha256>`
- **Deduplicação** — conteúdo idêntico é guardado uma só vez, entre todos os snapshots
- **Snapshots incrementais** — só conteúdo novo/alterado ocupa espaço novo
- **Restauração verificada** — todo objeto é re-hasheado antes de restaurar
- **Diff entre snapshots** — adicionados / removidos / alterados / inalterados
- **Poda + coleta de lixo** — mantém os N snapshots mais novos e libera objetos órfãos
- **Padrões de exclusão** por glob, **biblioteca + CLI**, **zero dependências** (Python 3.10+)

## Uso rápido

```bash
pip install .
python -m backup_vault --vault /mnt/backup/meu-cofre init
python -m backup_vault --vault /mnt/backup/meu-cofre snapshot ~/Documentos --label diario
python -m backup_vault --vault /mnt/backup/meu-cofre list
python -m backup_vault --vault /mnt/backup/meu-cofre verify <id>
python -m backup_vault --vault /mnt/backup/meu-cofre restore <id> ~/Documentos-restaurados
python -m backup_vault --vault /mnt/backup/meu-cofre prune --keep 7
```

## Testes

```bash
pip install pytest
python -m pytest -q   # 14 testes
```

## Licença

MIT — © 2026 Marcelo Sampaio. Veja [LICENSE](LICENSE).
