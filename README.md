# Cardiology News — Starter (Next.js)

Um starter mínimo para rodar o Cardiology News sem dependências extras de UI.
Inclui:
- UI simples em `/app/cardiology-news/page.tsx`
- Endpoints:
  - `GET /api/cardiology-news` → busca no PubMed (últimos 1, 3 ou 7 dias)
  - `POST /api/cardiology-news/email` → envia resumo por e-mail (SMTP)
- Utilitários PubMed em `/lib/pubmed.ts`

## Como rodar
```bash
npm install
npm run dev
# abrir http://localhost:3000/cardiology-news
```

## Variáveis (.env.local)
Copie `.env.example` para `.env.local` e preencha:
```
EUTILS_EMAIL=seu-email@exemplo.com
SMTP_HOST=smtp.seuprovedor.com
SMTP_PORT=587
SMTP_USER=usuario
SMTP_PASS=senha
FROM_EMAIL="Cardiology News <no-reply@seu-dominio.com>"
```

## Deploy
Recomendado na Vercel. Crie o projeto, conecte o repositório e adicione as envs.
"# cardiology-news-starter" 
