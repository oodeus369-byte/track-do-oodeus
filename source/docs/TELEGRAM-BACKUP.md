# Backup e acesso ao Telegram (canal Zim)

Scripts em `tools/`, usando somente a biblioteca padrão do Python.

## Configuração

Variáveis de ambiente do usuário (já configuradas neste PC):

- `TG_BOT_TOKEN` — token do bot `@oodeus_backup_bot` (obtido no @BotFather)
- `TG_CHAT_ID` — ID do canal Zim (`-1005947244400`)
- `TG_CHUNK_MB` — opcional, padrão **20** (partes acima disso derrubam a conexão aqui)

Os valores ficam fora do repositório. Nunca comitar o token.

## Arquivos

| Arquivo | Função |
|---|---|
| `tools/telegram_backup.py` | backup automático do projeto (ZIP, 6 partes, manifesto) |
| `tools/telegram_files.py` | acesso geral: enviar, listar, baixar |
| `C:\Users\maest\Backups\telegram-upload\telegram-index.json` | índice local nome → `file_id` |

## Comandos

```bash
cd "C:\Users\maest\OneDrive\Documentos\Projeto Padrão\track-oodeus-recon"

# backup automático do projeto
python tools/telegram_backup.py
python tools/telegram_backup.py --dry-run

# acesso geral ao canal
python tools/telegram_files.py --scan                  # indexa documentos novos enviados/encaminhados ao bot
python tools/telegram_files.py --list                  # lista o índice
python tools/telegram_files.py --list documentos       # filtra por categoria/nome
python tools/telegram_files.py --get NOME              # baixa/reconstrói um item
python tools/telegram_files.py --send CAMINHO --cat fotos  # envia com categoria
python tools/telegram_files.py --pin                   # publica e fixa o índice no canal
python tools/telegram_files.py --register manifesto.json  # registra um manifesto no índice
python tools/telegram_backup.py --restore manifesto.json  # reconstrói o ZIP do backup
```

Arquivos baixados/reconstruídos vão para `C:\Users\maest\Backups\telegram-upload\downloads\`.

## Agendamento

Automação ativa: **Backup Telegram Zim** (`aut_223fec42b001KtAS2gRwPVsdgK`), cron `0 3 * * *` (03:00, hora local `America/Bahia`). Ela executa `tools/telegram_backup.py` e envia um novo backup com manifesto ao canal. O PC precisa estar ligado no horário; execuções perdidas ficam marcadas como *late/skipped*.

## Como o agente acessa o Telegram

O bot vê somente o que chega a ele: arquivos enviados pelo script ou mensagens/arquivos **encaminhados** para `@oodeus_backup_bot`. Mensagens Salvas e chats onde o bot não participa são invisíveis. Para um vídeo grande, suba pelo Telegram Desktop direto no Zim e encaminhe a mensagem ao bot — o encaminhamento mantém o `file_id`, sem reenviar o arquivo.

## Organização sem pastas

O Telegram não tem pastas dentro do canal. A organização funciona por três camadas:

1. **Categoria no índice:** `--send ARQUIVO --cat documentos|fotos|videos|audios|projeto` guarda a categoria no `telegram-index.json` e filtra com `--list documentos`.
2. **Nome/legenda:** os arquivos enviados pelo bot recebem prefixo `categoria_nome` e legenda `#categoria`. Assim você também encontra coisas pelo nome no próprio Telegram.
3. **Índice fixado:** `--pin` publica uma mensagem com todos os itens e a fixa no topo do Zim. Clique nela para ver a lista; para baixar, peça ao agente com `--get NOME`.

Para separação ainda mais literal, crie **um canal por categoria** (por exemplo `Zim Documentos`, `Zim Fotos`) e adicione o bot como administrador em cada um — o Obsidian/Telegram agrupa canais em pastas na barra lateral. Isso exige criar os canais manualmente; o bot não cria canais.

## Ressalvas

- sem sincronização automática nem versionamento;
- limite de 2 GB por arquivo (4 GB no Premium);
- envie como **documento** para evitar compressão de fotos/vídeos;
- Mensagens Salvas/canal são nuvem do Telegram, **não** criptografia ponta a ponta;
- conectividade aqui limita envios de ~100 MB pelo Bot API — por isso as partes de 20 MB.
