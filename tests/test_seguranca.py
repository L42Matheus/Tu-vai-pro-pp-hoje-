from app.seguranca import fala_de_dinheiro, tem_contato_externo


def test_detecta_dinheiro():
    for t in ["me manda um pix", "Perdi a carteira, me empresta 50?", "vendo ingresso do camarote",
              "tenho abadá sobrando", "R$ 30 e é teu", "faz um depósito", "chave pix é meu cpf"]:
        assert fala_de_dinheiro(t), t
    for t in ["tô vendo o show agora", "bora dançar xote", "chego às 21h na pirâmide"]:
        assert not fala_de_dinheiro(t), t


def test_detecta_contato_externo():
    for t in ["me chama no zap", "meu insta é @forrozeira", "83 99999-1234", "(83) 98888 7777",
              "+55 83 912345678", "acessa www.golpe.com", "https://bit.ly/x", "manda no whatsapp", "wa.me/5583"]:
        assert tem_contato_externo(t), t
    for t in ["chego às 21h30", "tenho 25 anos", "o show começa 23h", "vou no dia 24/06"]:
        assert not tem_contato_externo(t), t
