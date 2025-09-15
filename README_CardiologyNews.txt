# Cardiology News (72h) — Runner mínimo

## Passos
1) Instale Python 3.10+.
2) Defina a variável de ambiente **SERPER_API_KEY** (crie a chave em https://serper.dev/).
3) Opcional: para e-mail, defina **SMTP_HOST**, **SMTP_PORT**, **SMTP_USER**, **SMTP_PASS**, **RECIPIENT**.
4) Rode:
```
python cardiology_news.py
```
Ou para enviar por e-mail:
```
python cardiology_news.py --send-email
```

Os arquivos:
- `cardiology_news.py` — script principal
- `agent_spec.json` — especificação do agente (pode editar a lista de jornais, etc.)

Gerado em: 2025-09-14T16:02:49.735204 UTC.
