import pytest

from app.anonymization.service import get_anonymizer

CPF_APELANTE = "123.456.789-00"
CPF_APELADO = "987.654.321-11"


@pytest.fixture(scope="module")
def anonymizer():
    return get_anonymizer()


def test_cpfs_sao_removidos_do_texto(anonymizer, corpus_juridico):
    # Com NER ativo, o Presidio (recognizer BR_CPF) já substitui o CPF por
    # <BR_CPF> antes da regex complementar rodar; em modo degradado, quem
    # cobre o CPF é só a regex ([CPF_OMITIDO]). Em ambos os casos, o número
    # do CPF não pode mais aparecer em texto plano.
    texto_anonimizado = anonymizer.sanitizar(corpus_juridico)

    assert CPF_APELANTE not in texto_anonimizado
    assert CPF_APELADO not in texto_anonimizado
    assert "<BR_CPF>" in texto_anonimizado or "[CPF_OMITIDO]" in texto_anonimizado


def test_regex_complementar_cobre_cpf_mesmo_sem_ner(anonymizer, corpus_juridico, monkeypatch):
    # Força o modo degradado para exercitar isoladamente a camada de regex
    # complementar, independentemente do NER estar disponível no ambiente.
    monkeypatch.setattr(anonymizer, "ner_ativo", False)

    texto_anonimizado = anonymizer.sanitizar(corpus_juridico)

    assert CPF_APELANTE not in texto_anonimizado
    assert CPF_APELADO not in texto_anonimizado
    assert "[CPF_OMITIDO]" in texto_anonimizado


def test_texto_sem_pii_permanece_intacto(anonymizer):
    texto = "O recurso foi conhecido e desprovido por unanimidade de votos."

    texto_anonimizado = anonymizer.sanitizar(texto)

    assert texto_anonimizado == texto


def test_sanitizar_nao_levanta_excecao_em_modo_degradado(anonymizer, corpus_juridico):
    # Independentemente de o modelo spaCy estar instalado ou não, sanitizar()
    # deve sempre retornar uma string, nunca lançar exceção.
    resultado = anonymizer.sanitizar(corpus_juridico)
    assert isinstance(resultado, str)
    assert anonymizer.modo in ("presidio_pt", "regex_only")


@pytest.mark.skipif(not get_anonymizer().ner_ativo, reason="Requer o modelo spaCy pt_core_news_lg instalado")
def test_nomes_proprios_sao_mascarados_quando_ner_ativo(anonymizer, corpus_juridico):
    texto_anonimizado = anonymizer.sanitizar(corpus_juridico)

    assert "Maria dos Santos" not in texto_anonimizado
    assert "João da Silva" not in texto_anonimizado
    assert "<PERSON>" in texto_anonimizado


@pytest.mark.skipif(not get_anonymizer().ner_ativo, reason="Requer o modelo spaCy pt_core_news_lg instalado")
def test_sanitizar_nao_emite_avisos_do_presidio(anonymizer, caplog):
    # O spaCy marca "Superior Tribunal de Justiça" etc. como MISC, entidade que não usamos:
    # sem labels_to_ignore, cada ocorrência gerava um aviso (milhares por documento real).
    texto = "O Superior Tribunal de Justiça, por meio da Súmula 479, julgou o Recurso Especial, relatado por Nancy Andrighi."

    with caplog.at_level("WARNING"):
        anonymizer.sanitizar(texto)

    assert "MISC" not in caplog.text


def test_dividir_em_blocos_preserva_o_texto_e_os_offsets():
    from app.anonymization.service import _dividir_em_blocos

    texto = ("Parágrafo de teste com algumas palavras.\n\n" * 50) + "x" * 300  # termina sem separador
    blocos = _dividir_em_blocos(texto, tamanho_max=200)

    assert all(len(b) <= 200 for _, b in blocos)
    assert "".join(b for _, b in blocos) == texto
    assert all(texto[off : off + len(b)] == b for off, b in blocos)


@pytest.mark.skipif(not get_anonymizer().ner_ativo, reason="Requer o modelo spaCy pt_core_news_lg instalado")
def test_sanitizar_texto_maior_que_o_limite_do_spacy(anonymizer, monkeypatch):
    # Textos > nlp.max_length (1.000.000 de caracteres) levantavam ValueError [E088] -> HTTP 500.
    # Reduz o tamanho do bloco para simular o caso sem gerar um texto gigante.
    monkeypatch.setattr("app.anonymization.service.TAMANHO_MAX_BLOCO_NER", 300)
    paragrafo = "O recurso foi desprovido. A parte João da Silva, CPF 123.456.789-00, compareceu.\n\n"
    texto = paragrafo * 20

    texto_anonimizado = anonymizer.sanitizar(texto)

    assert "123.456.789-00" not in texto_anonimizado
    assert "João da Silva" not in texto_anonimizado
    assert texto_anonimizado.count("O recurso foi desprovido.") == 20
