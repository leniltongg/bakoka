# Bakôka Med Center: site e painel

Site da Bakôka com catálogo de produtos e um painel (`/admin`) onde os funcionários cadastram, editam, ocultam e excluem produtos.

Feito em Python com Flask, banco Postgres e publicação no Railway.

## O que tem

**Site público (`/`)**
- Catálogo vindo do banco de dados, com filtro por categoria e busca.
- Botão "Quero este": o cliente escolhe a loja (Paulo Afonso ou Delmiro Gouveia) e a mensagem vai pronta para o WhatsApp, com o nome e a foto do produto.
- Os produtos marcados como destaque aparecem no topo.

**Painel (`/admin`)**
- Login com e-mail e senha.
- Cadastrar produto com foto (no celular dá para tirar a foto na hora).
- Editar, ocultar (quando acaba no estoque), destacar e excluir.
- Administrador cadastra e remove funcionários e redefine senhas.
- Cada pessoa pode trocar a própria senha.

**Segurança**
- Senhas guardadas com hash (ninguém consegue ler, nem você).
- Proteção CSRF em todos os formulários.
- Bloqueio de 15 minutos depois de 6 tentativas erradas de login.
- Funcionário comum não acessa a área de usuários.

## Publicar no Railway

1. No Railway, crie um projeto novo: **New Project → Deploy from GitHub repo** e escolha `leniltongg/bakoka`, branch **`app`**.
2. No mesmo projeto, adicione um banco: **New → Database → PostgreSQL**.
3. No serviço do site, abra **Variables** e crie:
   - `DATABASE_URL` = `${{Postgres.DATABASE_URL}}` (referência ao banco)
   - `SECRET_KEY` = uma frase longa e aleatória (ex.: gere em https://randomkeygen.com)
   - `ADMIN_EMAIL` = o e-mail do primeiro administrador
   - `ADMIN_SENHA` = a senha dele (troque depois em "Minha senha")
   - `CREDITO_LINK` (opcional) = link do "Site feito por Lenilton", ex.: `https://wa.me/55759XXXXXXXX`
4. Em **Settings → Networking**, clique em **Generate Domain** para ter um endereço `.up.railway.app`.
5. Quando tiver o domínio próprio (ex.: `bakokamed.com.br`), adicione em **Settings → Networking → Custom Domain** e aponte o DNS no Registro.br como o Railway indicar.

Na primeira vez que o site sobe, ele cria as tabelas, o administrador e os 7 produtos iniciais sozinho.

## Rodar no computador

```bash
pip install -r requirements.txt
ADMIN_EMAIL=voce@email.com ADMIN_SENHA=umasenhaforte python app.py
```

Abra http://localhost:5000 (site) e http://localhost:5000/admin (painel). Sem `DATABASE_URL`, ele usa um arquivo SQLite local (`bakoka.db`).

## Onde mexer

| O quê | Onde |
|---|---|
| Lojas, endereços, horários, WhatsApps | `app.py`, lista `LOJAS` |
| Categorias | `app.py`, lista `CATEGORIAS` |
| Visual do site | `templates/site.html` |
| Visual do painel | `templates/admin/` |

## Aparecer no Google

O site já vem preparado:
- Cada produto tem a própria página (`/produto/5-curativos-com-prata`), com título e descrição próprios. É também o link que vai no WhatsApp, com a foto na prévia.
- `/sitemap.xml` lista todas as páginas e se atualiza sozinho quando um produto é cadastrado.
- `/robots.txt` libera o site e esconde o painel `/admin`.
- A página inicial tem a ficha da empresa para o Google (dados estruturados), com endereço, telefone e horário das duas lojas.

Depois de publicar:
1. Entre no [Google Search Console](https://search.google.com/search-console), adicione o site como "Prefixo do URL" e escolha a verificação por "Tag HTML".
2. Copie só o código de dentro de `content="..."` e coloque na variável `GOOGLE_VERIFICACAO` do Railway. Espere o site reiniciar e clique em Verificar.
3. Em "Sitemaps", envie `sitemap.xml`.
4. No Perfil da Empresa no Google de cada loja, coloque o link do site.
