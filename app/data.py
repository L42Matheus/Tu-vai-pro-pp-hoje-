"""Conteúdo demonstrativo da versão 0.1. Perfis, grupos e ofertas são fictícios."""

EDICAO = "São João 2027"
TOTAL_DIAS_PADRAO = 30  # duração oficial de 2027 ainda a confirmar

# ---------------------------------------------------------------- Passe do PP
CORREIO_PRODUTO = "correio-elegante"
CORREIO_CENTAVOS = 199

PASSE = {
    "produto": "passe-2027",
    "nome": "Passe do PP",
    "preco_centavos": 1590,
    "validade": "toda a temporada do São João 2027",
    "beneficios": [
        ("balao", "noite", "Resenha", "Publica looks, comenta e reage."),
        ("coracao", "fogo", "Meu par de forró", "Dá match e conversa."),
        ("pessoas", "ceu", "Bora junto", "Cria turmas e participa dos chats."),
        ("carta", "chita", "Correio elegante", "Recebe e retribui bilhetes."),
        ("calendario", "noite", "Meu São João completo", "Marca todas as noites e ganha as conquistas."),
        ("estrela", "milho", "Selo do Passe", "Aparece no perfil e no story."),
    ],
}

# ---------------------------------------------------------------- Correio elegante
MENSAGENS_PRONTAS = [
    "Não sei dançar forró direito, mas contigo eu arrisco até uma quadrilha inteira.",
    "Tu é mais bonita(o) que fogueira acesa em noite de São João.",
    "Se tu fosse milho, eu virava pamonha só pra ficar do teu lado.",
    "Meu coração tá mais animado que sanfona em fim de show.",
    "Bora dividir uma canjica e ver no que dá?",
    "Tu não é o Parque do Povo, mas eu ia todo dia te ver.",
]

PERFIS = [
    {"id": 1, "nome": "Mariana", "idade": 26, "cidade": "Recife – PE",
     "bio": "Primeira vez no PP, doida pra aprender a dançar.",
     "interesses": ["Aprender a dançar forró", "Conhecer pessoas", "Curtir os shows", "Experimentar comidas típicas"],
     "retribui": True},
    {"id": 2, "nome": "Caio", "idade": 29, "cidade": "Campina Grande – PB",
     "bio": "Campinense raiz. Conheço cada barraca de milho do parque.",
     "interesses": ["Fazer novas amizades", "Conhecer a cultura nordestina", "Experimentar comidas típicas"],
     "retribui": False},
    {"id": 3, "nome": "Larissa", "idade": 24, "cidade": "João Pessoa – PB",
     "bio": "Forró pé de serra e uma boa resenha.",
     "interesses": ["Encontrar um xodó", "Curtir os shows", "Conhecer pessoas"],
     "retribui": True},
    {"id": 4, "nome": "Thiago", "idade": 31, "cidade": "Natal – RN",
     "bio": "Vim com a turma do trabalho, procurando mais gente pra resenha.",
     "interesses": ["Fazer novas amizades", "Curtir os shows", "Conhecer Campina Grande"],
     "retribui": True},
    {"id": 5, "nome": "Beatriz", "idade": 27, "cidade": "São Paulo – SP",
     "bio": "Turista apaixonada pela cultura nordestina.",
     "interesses": ["Conhecer Campina Grande", "Conhecer a cultura nordestina", "Aprender a dançar forró", "Experimentar comidas típicas"],
     "retribui": False},
    {"id": 6, "nome": "Rafael", "idade": 25, "cidade": "Caruaru – PE",
     "bio": "Quero um xodó pra dividir uma canjica, dançar juntinho e continuar de mãos dadas quando o São João acabar.",
     "interesses": ["Encontrar um xodó", "Curtir os shows", "Conhecer Campina Grande"],
     "retribui": True},
]

CORREIO_BOAS_VINDAS = {"perfil_id": 3, "mensagem": MENSAGENS_PRONTAS[0]}

ASSUNTOS_CONTATO = {"sugestao": "Sugestão", "bug": "Bug ou problema no app", "duvida": "Dúvida", "loja": "Área da loja (acesso, plano, Pix)",
                    "outro": "Outro assunto"}

# ---------------------------------------------------------------- Bora junto?
GRUPO_DAS_QUADRILHAS = ("Turma das quadrilhas", "Combina de assistir às quadrilhas e torcer junto.", 8, 0, 1)
GRUPO_FEIRA_DA_PRATA = (
    "Partiu Feira da Prata", "Bora esticar a noite depois do show.", 35, "Pós-show de sábado", "Feira da Prata",
)
EXEMPLO_SOLTEIROS = 400
GRUPOS_INICIAIS = [
    ("Turistando no PP", "Primeira vez no São João de Campina? Chega junto e bora conhecer tudo!", 12, 0, 0),
    ("Galera do forró raiz", "Bora dançar até amanhecer", 24, 0, 0),
    ("Solteiros no PP", "Amizades, resenhas e novas conexões", EXEMPLO_SOLTEIROS, 0, 0),
    GRUPO_DAS_QUADRILHAS,
]

# ---------------------------------------------------------------- Meu par de forró
INTERESSES = [
    "Aprender a dançar forró", "Conhecer pessoas", "Encontrar um xodó",
    "Fazer novas amizades", "Conhecer Campina Grande", "Curtir os shows",
    "Experimentar comidas típicas", "Conhecer a cultura nordestina",
]

# ---------------------------------------------------------------- Passaporte junino
MISSOES = [
    {"id": "comida", "titulo": "Experimentar uma comida típica", "pontos": 100},
    {"id": "cultural", "titulo": "Visitar uma atração cultural", "pontos": 150},
    {"id": "restaurante", "titulo": "Conhecer um restaurante parceiro", "pontos": 100},
    {"id": "desafio", "titulo": "Participar de um desafio junino", "pontos": 200},
    {"id": "artesanato", "titulo": "Visitar uma feira de artesanato", "pontos": 100},
]

RECOMPENSAS_PASSAPORTE = [
    {"pontos": 300, "descricao": "Pamonha grátis em barraca parceira"},
    {"pontos": 500, "descricao": "20% de desconto em restaurante parceiro"},
    {"pontos": 650, "descricao": "Brinde exclusivo do aPPZeiros"},
]

CIRCUITOS = [
    ("Rota do milho", "Barracas e restaurantes"),
    ("Rota do forró", "Casas de shows e eventos"),
    ("Rota cultural", "Atrações e espaços culturais"),
    ("Rota do look junino", "Lojas de roupas"),
    ("Rota gastronômica", "Bares e restaurantes"),
    ("Rota do turista", "Hotéis e agências"),
]

# ---------------------------------------------------------------- Resenha do PP
MEMES = [
    {"id": 1, "texto": "Eu: esse ano vou economizar no São João.\nTambém eu: comprando 4 looks para ir ao PP.", "curtidas": 248},
    {"id": 2, "texto": "Minha mãe: tu vai pro PP de novo?\nEu, no 17º dia seguido: é cultura, mãe.", "curtidas": 191},
    {"id": 3, "texto": "Ninguém:\nO forrozeiro às 4h da manhã: só mais uma música.", "curtidas": 305},
]

ENQUETES = [
    {"id": "tipo-forrozeiro", "pergunta": "Qual é o teu tipo de forrozeiro?",
     "opcoes": ["Pé de serra raiz", "Só vou pelos shows", "Vou pela comida", "Dança até o sol nascer"],
     "base": [40, 55, 33, 47]},
    {"id": "look-noite", "pergunta": "O look junino da noite é...",
     "opcoes": ["Xadrez clássico", "Chapéu de couro", "Florido com laço", "Camisa do time mesmo"],
     "base": [61, 28, 44, 19]},
]

# ---------------------------------------------------------------- Bora, guia!
# Roteiro ilustrativo; preços e horários não confirmados para 2027.
INTERESSES_GUIA = ["passeio", "cultura", "gastronomia", "compras", "forró"]

SLOTS_GUIA = [
    {"hora": 14, "rotulo": "14h", "prioridade": 5, "opcoes": [
        {"titulo": "Feira Central", "descricao": "Conhecer a feira mais tradicional da cidade.", "custo": 15, "tags": ["cultura", "gastronomia", "compras"]},
        {"titulo": "Centro histórico", "descricao": "Caminhada pelo centro e pela Rua Maciel Pinheiro.", "custo": 0, "tags": ["passeio"]},
    ]},
    {"hora": 15, "rotulo": "15h", "prioridade": 3, "opcoes": [
        {"titulo": "Passeio pelo Açude Velho", "descricao": "Conhecer os monumentos e tirar fotos.", "custo": 0, "tags": ["passeio", "cultura"]},
    ]},
    {"hora": 16, "rotulo": "16h", "prioridade": 4, "opcoes": [
        {"titulo": "Experiência cultural", "descricao": "Visitar o Museu de Arte Popular da Paraíba, sujeito ao funcionamento.", "custo": 20, "tags": ["cultura"]},
        {"titulo": "Vila do Artesão", "descricao": "Artesanato regional e lembranças.", "custo": 40, "tags": ["compras", "cultura"]},
    ]},
    {"hora": 17.5, "rotulo": "17h30", "prioridade": 2, "opcoes": [
        {"titulo": "Gastronomia regional", "descricao": "Experimentar comidas típicas.", "custo": 65, "tags": ["gastronomia"]},
        {"titulo": "Lanche junino", "descricao": "Milho, pamonha e canjica nas barracas.", "custo": 25, "tags": ["gastronomia"]},
    ]},
    {"hora": 19, "rotulo": "19h", "prioridade": 1, "opcoes": [
        {"titulo": "Parque do Povo", "descricao": "Curtir a programação da festa.", "custo": 35, "tags": ["forró", "passeio"]},
    ]},
]


# ---------------------------------------------------------------- RG Junino (brincadeira)
TIPOS_FORROZEIRO = [
    "Pé de serra raiz", "Só vou pelos shows", "Vou pela comida", "Dança até o sol nascer",
    "Turista apaixonado(a)", "Patrimônio do PP", "Perdido(a) no PP",
]
DANCAS = ["Xote", "Baião", "Arrasta-pé", "Forró pé de serra", "Quadrilha", "Só balanço o pé"]


# ---------------------------------------------------------------- Programação (exemplo)
# A grade oficial de 2027 ainda não saiu: tudo aqui é ilustrativo.
PROGRAMACAO = [
    {"dia": "Sexta", "atracoes": [("19h", "Quadrilha junina", "Palco das quadrilhas"),
                                  ("21h", "Trio pé de serra", "Ilhas de forró"),
                                  ("23h", "Show principal", "Palco principal")]},
    {"dia": "Sábado", "atracoes": [("18h", "Forró pé de serra", "Ilhas de forró"),
                                   ("21h", "Atração nacional", "Palco principal"),
                                   ("00h", "Forró até amanhecer", "Ilhas de forró")]},
    {"dia": "Domingo", "atracoes": [("17h", "Sanfoneiros da região", "Palco alternativo"),
                                    ("20h", "Show de encerramento", "Palco principal")]},
]

# Desativados por enquanto: o link direto volta pro Explorar (o cartão lá mostra "Indisponível por enquanto").
# O Passaporte só volta quando tiver parceiros reais: as recompensas abaixo são promessas.
PASSAPORTE_ATIVO = False
GUIA_ATIVO = False

# avatares de exemplo para "Quem vai hoje?" enquanto não há gente real

# Área da loja: planos da temporada (pagos uma vez por Pix). As primeiras FUNDADORES_VAGAS lojas
# no plano Barraca pagam o preço de fundador.
PLANOS_LOJA = {
    "barraca": {"nome": "Barraca", "centavos": 4990, "itens": 5,
                "beneficios": ["Perfil da loja com logo e WhatsApp", "Cardápio com 5 itens", "Pino verificado no PP City",
                               "Vitrine do PP Market", "Números de visitas e cliques"]},
    "destaque": {"nome": "Barraca Destaque", "centavos": 9990, "itens": 10,
                 "beneficios": ["Tudo do plano Barraca", "Cardápio com 10 itens (5 em destaque)",
                                "Primeiras posições na vitrine", "Aparece no Chega mais, na home",
                                "Pino maior com a logo no PP City"]},
}
FUNDADORES_VAGAS = 20
FUNDADORES_CENTAVOS = 2990
