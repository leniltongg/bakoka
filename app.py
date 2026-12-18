"""
Site da Bakôka Med Center
Site público com catálogo + painel /admin para os funcionários cadastrarem produtos.

Variáveis de ambiente (configure no Railway):
  DATABASE_URL   endereço do Postgres (o Railway preenche sozinho ao ligar o banco)
  SECRET_KEY     uma frase longa e aleatória, usada para proteger o login
  ADMIN_EMAIL    e-mail do primeiro administrador (criado só se não houver nenhum usuário)
  ADMIN_SENHA    senha desse primeiro administrador
  CREDITO_LINK   (opcional) link do "Site feito por Lenilton", ex.: https://wa.me/55...
  GOOGLE_VERIFICACAO (opcional) código de verificação do Google Search Console (só o código)
"""
import io
import os
import re
import unicodedata
import secrets
import time
from datetime import datetime, timezone
from functools import wraps

from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   send_file, session, url_for)
from flask_sqlalchemy import SQLAlchemy
from werkzeug.middleware.proxy_fix import ProxyFix
from PIL import Image, ImageOps
from werkzeug.security import check_password_hash, generate_password_hash

BASE = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__)
# o Railway fica na frente do site (proxy): isso faz os links completos saírem com https
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

# ---------------------------------------------------------------- configuração
db_url = os.environ.get("DATABASE_URL", "sqlite:///" + os.path.join(BASE, "bakoka.db"))
# O Railway entrega "postgres://...", mas o SQLAlchemy quer "postgresql+psycopg://..."
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql+psycopg://", 1)
elif db_url.startswith("postgresql://"):
    db_url = db_url.replace("postgresql://", "postgresql+psycopg://", 1)

app.config.update(
    SQLALCHEMY_DATABASE_URI=db_url,
    SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
    SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
    MAX_CONTENT_LENGTH=10 * 1024 * 1024,          # fotos de até 10 MB
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("RAILWAY_ENVIRONMENT") is not None,
    PERMANENT_SESSION_LIFETIME=60 * 60 * 12,       # login dura 12 horas
)

db = SQLAlchemy(app)

CATEGORIAS = [
    ("Fraldas", "Geriátricas e infantis"),
    ("Curativos e feridas", "Coberturas e tratamento"),
    ("Primeiros socorros", "Kits completos"),
    ("Ortopédicos", "Joelheira, tornozeleira, munhequeira"),
    ("Massageadores", "Alívio e bem-estar"),
    ("Inaladores", "Nebulização em casa"),
    ("Sapatos e Crocs", "Conforto para o dia a dia"),
    ("Conforto e apoio", "Travesseiros e encostos"),
    ("Para clínicas", "Higienização e esterilização"),
]
NOMES_CATEGORIAS = [c[0] for c in CATEGORIAS]

LOJAS = [
    {"uf": "BA", "cidade": "Paulo Afonso", "endereco": "R. São Francisco, 320, Centro",
     "whats": "5575992962262", "whats_txt": "(75) 99296-2262", "tel": "(75) 3281-2615",
     "horario": ["Seg a sex: 8h30 às 12h30 e 14h às 18h", "Sábado: 8h30 às 13h", "Domingo: fechado"],
     "horas": ["Mo-Fr 08:30-12:30", "Mo-Fr 14:00-18:00", "Sa 08:30-13:00"],
     "mapa": "https://www.google.com/maps/place/data=!4m2!3m1!1s0x709310589b84e45:0xb96e0609f78a785a"},
    {"uf": "AL", "cidade": "Delmiro Gouveia", "endereco": "R. Treze de Maio, 421, Centro",
     "whats": "5582999158651", "whats_txt": "(82) 99915-8651", "tel": None,
     "horario": ["Seg a sex: 8h30 às 12h30 e 14h às 18h", "Sábado: 9h às 13h", "Domingo: fechado"],
     "horas": ["Mo-Fr 08:30-12:30", "Mo-Fr 14:00-18:00", "Sa 09:00-13:00"],
     "mapa": "https://www.google.com/maps/place/data=!4m2!3m1!1s0x7092757d95bf4b3:0x9b5d3e9b8b9e0129"},
]


def dados_estruturados():
    """Ficha da empresa em JSON-LD: um código invisível que diz ao Google que isto é uma loja,
    com endereço, telefone e horário de cada unidade."""
    site = url_for("inicio", _external=True)
    lojas = []
    for l in LOJAS:
        rua = l["endereco"].rsplit(",", 1)[0]
        lojas.append({
            "@type": "Store", "name": f"Bakôka Med Center {l['cidade']}",
            "image": url_for("static", filename="img/logo.png", _external=True), "url": site,
            "telephone": "+" + l["whats"],
            "address": {"@type": "PostalAddress", "streetAddress": rua, "addressLocality": l["cidade"],
                        "addressRegion": l["uf"], "addressCountry": "BR"},
            "openingHours": l["horas"], "hasMap": l["mapa"],
        })
    return {"@context": "https://schema.org", "@type": "Organization", "name": "Bakôka Med Center",
            "url": site, "logo": url_for("static", filename="img/logo.png", _external=True),
            "description": "Artigos médicos, ortopédicos e produtos para clínicas em Paulo Afonso (BA) e Delmiro Gouveia (AL).",
            "subOrganization": lojas}


# ---------------------------------------------------------------- banco de dados
def agora():
    return datetime.now(timezone.utc)


class Usuario(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(80), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    senha_hash = db.Column(db.String(255), nullable=False)
    admin = db.Column(db.Boolean, default=False, nullable=False)
    criado_em = db.Column(db.DateTime(timezone=True), default=agora)

    def definir_senha(self, senha):
        self.senha_hash = generate_password_hash(senha)

    def confere_senha(self, senha):
        return check_password_hash(self.senha_hash, senha)


class Produto(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(120), nullable=False)
    descricao = db.Column(db.String(200), default="")
    categoria = db.Column(db.String(60), nullable=False)
    foto = db.Column(db.LargeBinary)              # a foto fica guardada no próprio banco
    foto_versao = db.Column(db.Integer, default=1)  # muda quando a foto é trocada (evita cache velho)
    ativo = db.Column(db.Boolean, default=True, nullable=False)     # aparece no site?
    destaque = db.Column(db.Boolean, default=False, nullable=False)  # aparece no topo?
    criado_em = db.Column(db.DateTime(timezone=True), default=agora)
    atualizado_em = db.Column(db.DateTime(timezone=True), default=agora, onupdate=agora)
    atualizado_por = db.Column(db.String(80), default="")

    @property
    def slug(self):
        """Nome em formato de endereço: "Curativos com prata" vira "curativos-com-prata"."""
        t = unicodedata.normalize("NFKD", self.nome).encode("ascii", "ignore").decode().lower()
        return re.sub(r"[^a-z0-9]+", "-", t).strip("-") or "produto"


def preparar_foto(arquivo_bytes):
    """Abre a imagem enviada, gira conforme o celular, reduz para no máximo 1000 px e salva em JPEG."""
    try:
        img = Image.open(io.BytesIO(arquivo_bytes))
        img = ImageOps.exif_transpose(img)
        img.thumbnail((1000, 1000))
        if img.mode in ("RGBA", "LA", "P"):
            fundo = Image.new("RGB", img.size, "white")
            img = img.convert("RGBA")
            fundo.paste(img, mask=img.split()[-1])
            img = fundo
        else:
            img = img.convert("RGB")
        saida = io.BytesIO()
        img.save(saida, "JPEG", quality=85, optimize=True)
        return saida.getvalue()
    except Exception:
        return None


def iniciar_banco():
    """Cria as tabelas, o primeiro administrador e os produtos iniciais (só na primeira vez)."""
    db.create_all()

    if Usuario.query.count() == 0:
        email = os.environ.get("ADMIN_EMAIL")
        senha = os.environ.get("ADMIN_SENHA")
        if email and senha:
            u = Usuario(nome="Administrador", email=email.strip().lower(), admin=True)
            u.definir_senha(senha)
            db.session.add(u)

    if Produto.query.count() == 0:
        iniciais = [
            ("Travesseiro hospitalar", "Impermeável, fácil de higienizar", "Conforto e apoio", "travesseiro.jpg", True),
            ("Encosto triangular", "Espuma macia, capa lavável", "Conforto e apoio", "encosto.jpg", True),
            ("Encosto de pescoço", "Para viagem e descanso", "Conforto e apoio", "encosto-pescoco.jpg", True),
            ("Pielsana óleo sachet", "Prevenção e tratamento de feridas", "Curativos e feridas", "pielsana.jpg", True),
            ("Curativos com prata", "Acticare Ag e Silvercare", "Curativos e feridas", "curativos-prata.jpg", True),
            ("Fortzyme Plus", "Detergente enzimático", "Para clínicas", "fortzyme.jpg", True),
            ("Água destilada 5L", "Para autoclave e equipamentos", "Para clínicas", "agua-destilada.jpg", False),
        ]
        for nome, desc, cat, arq, dest in iniciais:
            caminho = os.path.join(BASE, "static", "seed", arq)
            foto = None
            if os.path.exists(caminho):
                with open(caminho, "rb") as f:
                    foto = preparar_foto(f.read())
            db.session.add(Produto(nome=nome, descricao=desc, categoria=cat, foto=foto,
                                   destaque=dest, atualizado_por="Sistema"))
    db.session.commit()


# ---------------------------------------------------------------- segurança
def usuario_atual():
    if "uid" not in session:
        return None
    if not hasattr(g, "_usuario"):
        g._usuario = db.session.get(Usuario, session["uid"])
    return g._usuario


def login_obrigatorio(f):
    @wraps(f)
    def decorada(*a, **k):
        if not usuario_atual():
            return redirect(url_for("login", proximo=request.path))
        return f(*a, **k)
    return decorada


def admin_obrigatorio(f):
    @wraps(f)
    def decorada(*a, **k):
        u = usuario_atual()
        if not u:
            return redirect(url_for("login", proximo=request.path))
        if not u.admin:
            abort(403)
        return f(*a, **k)
    return decorada


def token_csrf():
    """Código secreto por sessão que todo formulário do admin envia de volta (protege contra ataques CSRF)."""
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


@app.before_request
def conferir_csrf():
    if request.method == "POST":
        enviado = request.form.get("csrf", "")
        if not enviado or not secrets.compare_digest(enviado, session.get("csrf", "")):
            abort(400, "Formulário expirado. Volte, atualize a página e tente de novo.")


app.jinja_env.globals.update(csrf=token_csrf, usuario_atual=usuario_atual,
                             google_verificacao=os.environ.get("GOOGLE_VERIFICACAO", ""))

# limite simples de tentativas de login: 6 erros a cada 15 minutos por IP
_tentativas = {}


def bloqueado(ip):
    agora_s = time.time()
    lista = [t for t in _tentativas.get(ip, []) if agora_s - t < 900]
    _tentativas[ip] = lista
    return len(lista) >= 6


def registrar_erro(ip):
    _tentativas.setdefault(ip, []).append(time.time())


@app.after_request
def cabecalhos(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "SAMEORIGIN"
    resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if request.path.startswith("/admin"):
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["X-Robots-Tag"] = "noindex, nofollow"   # o painel nunca aparece no Google
    return resp


# ---------------------------------------------------------------- site público
@app.route("/")
def inicio():
    produtos = (Produto.query.filter_by(ativo=True)
                .order_by(Produto.destaque.desc(), Produto.nome).all())
    destaques = [p for p in produtos if p.destaque][:4]
    contagem = {c: 0 for c in NOMES_CATEGORIAS}
    for p in produtos:
        contagem[p.categoria] = contagem.get(p.categoria, 0) + 1
    return render_template("site.html", produtos=produtos, destaques=destaques, ld=dados_estruturados(),
                           categorias=CATEGORIAS, contagem=contagem, lojas=LOJAS,
                           credito_link=os.environ.get("CREDITO_LINK", ""))


@app.route("/produto/<int:pid>-<slug>")
@app.route("/produto/<int:pid>")
def produto(pid, slug=None):
    """Página de um produto: aparece no Google e é o link que vai no WhatsApp
    (o WhatsApp mostra a prévia com a foto)."""
    p = db.session.get(Produto, pid)
    if not p or not p.ativo:
        return redirect(url_for("inicio"))
    if slug != p.slug:   # endereço sempre com o nome atual do produto
        return redirect(url_for("produto", pid=p.id, slug=p.slug), 301)
    outros = (Produto.query.filter(Produto.ativo.is_(True), Produto.categoria == p.categoria, Produto.id != p.id)
              .order_by(Produto.destaque.desc(), Produto.nome).limit(4).all())
    return render_template("produto.html", p=p, outros=outros, lojas=LOJAS,
                           credito_link=os.environ.get("CREDITO_LINK", ""))


@app.route("/robots.txt")
def robots():
    txt = f"User-agent: *\nDisallow: /admin\nAllow: /\n\nSitemap: {url_for('sitemap', _external=True)}\n"
    return app.response_class(txt, mimetype="text/plain")


@app.route("/sitemap.xml")
def sitemap():
    """Lista de todas as páginas do site para o Google encontrar (atualiza sozinha)."""
    produtos = Produto.query.filter_by(ativo=True).order_by(Produto.id).all()
    ultima = max([p.atualizado_em for p in produtos if p.atualizado_em] or [agora()])
    linhas = ['<?xml version="1.0" encoding="UTF-8"?>',
              '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
              f"<url><loc>{url_for('inicio', _external=True)}</loc><lastmod>{ultima:%Y-%m-%d}</lastmod><priority>1.0</priority></url>"]
    for p in produtos:
        data = (p.atualizado_em or ultima).strftime("%Y-%m-%d")
        linhas.append(f"<url><loc>{url_for('produto', pid=p.id, slug=p.slug, _external=True)}</loc><lastmod>{data}</lastmod><priority>0.7</priority></url>")
    linhas.append("</urlset>")
    return app.response_class("\n".join(linhas), mimetype="application/xml")


@app.route("/produto/<int:pid>/foto.jpg")
def foto_produto(pid):
    p = db.session.get(Produto, pid)
    if not p or not p.foto:
        abort(404)
    resp = send_file(io.BytesIO(p.foto), mimetype="image/jpeg")
    resp.headers["Cache-Control"] = "public, max-age=604800"
    return resp


@app.route("/saude")
def saude():
    return "ok"


# ---------------------------------------------------------------- admin: login
@app.route("/admin/login", methods=["GET", "POST"])
def login():
    if usuario_atual():
        return redirect(url_for("admin_produtos"))
    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0].strip()
    if request.method == "POST":
        if bloqueado(ip):
            flash("Muitas tentativas. Espere 15 minutos e tente de novo.", "erro")
            return render_template("admin/login.html"), 429
        email = request.form.get("email", "").strip().lower()
        senha = request.form.get("senha", "")
        u = Usuario.query.filter_by(email=email).first()
        if u and u.confere_senha(senha):
            session.clear()
            session.permanent = True
            session["uid"] = u.id
            destino = request.args.get("proximo", "")
            if not destino.startswith("/admin"):
                destino = url_for("admin_produtos")
            return redirect(destino)
        registrar_erro(ip)
        flash("E-mail ou senha incorretos.", "erro")
    return render_template("admin/login.html")


@app.route("/admin/sair", methods=["POST"])
def sair():
    session.clear()
    return redirect(url_for("login"))


# ---------------------------------------------------------------- admin: produtos
@app.route("/admin")
@app.route("/admin/produtos")
@login_obrigatorio
def admin_produtos():
    busca = request.args.get("q", "").strip()
    cat = request.args.get("cat", "")
    q = Produto.query
    if busca:
        q = q.filter(Produto.nome.ilike(f"%{busca}%"))
    if cat in NOMES_CATEGORIAS:
        q = q.filter_by(categoria=cat)
    produtos = q.order_by(Produto.ativo.desc(), Produto.nome).all()
    total = Produto.query.count()
    visiveis = Produto.query.filter_by(ativo=True).count()
    return render_template("admin/produtos.html", produtos=produtos, busca=busca, cat=cat,
                           categorias=NOMES_CATEGORIAS, total=total, visiveis=visiveis)


def salvar_produto(p):
    """Lê o formulário e preenche o produto. Devolve uma mensagem de erro ou None."""
    nome = request.form.get("nome", "").strip()
    descricao = request.form.get("descricao", "").strip()
    categoria = request.form.get("categoria", "")
    if not nome:
        return "Informe o nome do produto."
    if len(nome) > 120 or len(descricao) > 200:
        return "Nome ou descrição muito longos."
    if categoria not in NOMES_CATEGORIAS:
        return "Escolha uma categoria."
    arquivo = request.files.get("foto")
    if arquivo and arquivo.filename:
        foto = preparar_foto(arquivo.read())
        if not foto:
            return "Não consegui abrir a foto. Envie uma imagem JPG, PNG ou WEBP."
        p.foto = foto
        p.foto_versao = (p.foto_versao or 1) + 1
    elif not p.foto:
        return "Envie uma foto do produto."
    p.nome, p.descricao, p.categoria = nome, descricao, categoria
    p.ativo = request.form.get("ativo") == "1"
    p.destaque = request.form.get("destaque") == "1"
    p.atualizado_por = usuario_atual().nome
    return None


@app.route("/admin/produtos/novo", methods=["GET", "POST"])
@login_obrigatorio
def admin_novo():
    p = Produto(ativo=True, destaque=False, categoria=request.args.get("cat", ""))
    if request.method == "POST":
        erro = salvar_produto(p)
        if erro:
            flash(erro, "erro")
        else:
            db.session.add(p)
            db.session.commit()
            flash(f"Produto “{p.nome}” cadastrado.", "ok")
            return redirect(url_for("admin_produtos"))
    return render_template("admin/produto_form.html", p=p, novo=True, categorias=NOMES_CATEGORIAS)


@app.route("/admin/produtos/<int:pid>", methods=["GET", "POST"])
@login_obrigatorio
def admin_editar(pid):
    p = db.session.get(Produto, pid) or abort(404)
    if request.method == "POST":
        erro = salvar_produto(p)
        if erro:
            flash(erro, "erro")
        else:
            db.session.commit()
            flash(f"Produto “{p.nome}” atualizado.", "ok")
            return redirect(url_for("admin_produtos"))
    return render_template("admin/produto_form.html", p=p, novo=False, categorias=NOMES_CATEGORIAS)


@app.route("/admin/produtos/<int:pid>/alternar", methods=["POST"])
@login_obrigatorio
def admin_alternar(pid):
    """Botão rápido da lista: mostrar/ocultar (acabou no estoque) ou marcar destaque."""
    p = db.session.get(Produto, pid) or abort(404)
    campo = request.form.get("campo")
    if campo == "ativo":
        p.ativo = not p.ativo
        flash(f"“{p.nome}” {'voltou para o site' if p.ativo else 'foi ocultado do site'}.", "ok")
    elif campo == "destaque":
        p.destaque = not p.destaque
        flash(f"“{p.nome}” {'agora é destaque' if p.destaque else 'saiu dos destaques'}.", "ok")
    p.atualizado_por = usuario_atual().nome
    db.session.commit()
    return redirect(request.referrer or url_for("admin_produtos"))


@app.route("/admin/produtos/<int:pid>/excluir", methods=["POST"])
@login_obrigatorio
def admin_excluir(pid):
    p = db.session.get(Produto, pid) or abort(404)
    nome = p.nome
    db.session.delete(p)
    db.session.commit()
    flash(f"Produto “{nome}” excluído.", "ok")
    return redirect(url_for("admin_produtos"))


# ---------------------------------------------------------------- admin: usuários
@app.route("/admin/usuarios", methods=["GET", "POST"])
@admin_obrigatorio
def admin_usuarios():
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        email = request.form.get("email", "").strip().lower()
        senha = request.form.get("senha", "")
        if not nome or "@" not in email:
            flash("Preencha nome e um e-mail válido.", "erro")
        elif len(senha) < 8:
            flash("A senha precisa ter pelo menos 8 caracteres.", "erro")
        elif Usuario.query.filter_by(email=email).first():
            flash("Já existe um usuário com esse e-mail.", "erro")
        else:
            u = Usuario(nome=nome, email=email, admin=request.form.get("admin") == "1")
            u.definir_senha(senha)
            db.session.add(u)
            db.session.commit()
            flash(f"Usuário {nome} criado. Passe o e-mail e a senha para ele.", "ok")
            return redirect(url_for("admin_usuarios"))
    return render_template("admin/usuarios.html", usuarios=Usuario.query.order_by(Usuario.nome).all())


@app.route("/admin/usuarios/<int:uid>/excluir", methods=["POST"])
@admin_obrigatorio
def admin_excluir_usuario(uid):
    u = db.session.get(Usuario, uid) or abort(404)
    if u.id == usuario_atual().id:
        flash("Você não pode excluir a si mesmo.", "erro")
    elif u.admin and Usuario.query.filter_by(admin=True).count() <= 1:
        flash("Precisa existir pelo menos um administrador.", "erro")
    else:
        db.session.delete(u)
        db.session.commit()
        flash(f"Usuário {u.nome} removido.", "ok")
    return redirect(url_for("admin_usuarios"))


@app.route("/admin/usuarios/<int:uid>/senha", methods=["POST"])
@admin_obrigatorio
def admin_redefinir_senha(uid):
    u = db.session.get(Usuario, uid) or abort(404)
    senha = request.form.get("senha", "")
    if len(senha) < 8:
        flash("A nova senha precisa ter pelo menos 8 caracteres.", "erro")
    else:
        u.definir_senha(senha)
        db.session.commit()
        flash(f"Senha de {u.nome} redefinida.", "ok")
    return redirect(url_for("admin_usuarios"))


@app.route("/admin/minha-senha", methods=["GET", "POST"])
@login_obrigatorio
def minha_senha():
    if request.method == "POST":
        u = usuario_atual()
        atual = request.form.get("atual", "")
        nova = request.form.get("nova", "")
        if not u.confere_senha(atual):
            flash("A senha atual está incorreta.", "erro")
        elif len(nova) < 8:
            flash("A nova senha precisa ter pelo menos 8 caracteres.", "erro")
        elif nova != request.form.get("confirma", ""):
            flash("A confirmação não confere com a nova senha.", "erro")
        else:
            u.definir_senha(nova)
            db.session.commit()
            flash("Senha alterada.", "ok")
            return redirect(url_for("admin_produtos"))
    return render_template("admin/senha.html")


@app.errorhandler(413)
def grande_demais(e):
    flash("A foto é grande demais. Envie uma imagem de até 10 MB.", "erro")
    return redirect(request.referrer or url_for("admin_produtos"))


with app.app_context():
    iniciar_banco()

if __name__ == "__main__":
    app.run(debug=True, port=int(os.environ.get("PORT", 5000)))
