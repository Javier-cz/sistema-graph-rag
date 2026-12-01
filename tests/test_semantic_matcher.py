import json

from backend.services import semantic_matcher as sm


def test_empty_candidates_return_empty_result():
    assert sm.match_candidates_batch([]) == {}


def test_missing_api_key_does_not_call_openrouter(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    candidates = [
        {
            "id": "c1",
            "indice1": 0,
            "indice2": 1,
            "texto1": "El plazo de pago es de 15 días.",
            "texto2": "El pago deberá realizarse en quince días.",
        }
    ]

    result = sm.match_candidates_batch(candidates)

    assert result["c1"]["coincide"] is False
    assert result["c1"]["error"] == "OPENROUTER_API_KEY no está configurada"


def test_valid_batch_response(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")

    class FakeMessage:
        content = json.dumps({
            "resultados": [
                {
                    "id": "c1",
                    "coincide": True,
                    "confianza": 0.95,
                },
                {
                    "id": "c2",
                    "coincide": False,
                    "confianza": 0.90,
                },
            ]
        })

    class FakeChoice:
        message = FakeMessage()

    class FakeResponse:
        choices = [FakeChoice()]

    class FakeCompletions:
        def create(self, **kwargs):
            assert kwargs["model"] == sm.MODEL_NAME
            return FakeResponse()

    class FakeClient:
        def __init__(self, **kwargs):
            self.chat = type(
                "FakeChat",
                (),
                {"completions": FakeCompletions()},
            )()

    monkeypatch.setattr(sm, "OpenAI", FakeClient)

    candidates = [
        {
            "id": "c1",
            "indice1": 0,
            "indice2": 0,
            "texto1": "La entidad pagará en 15 días.",
            "texto2": "El pago se efectuará dentro de quince días.",
        },
        {
            "id": "c2",
            "indice1": 1,
            "indice2": 1,
            "texto1": "Se exige un informe mensual.",
            "texto2": "Se establece una auditoría anual.",
        },
    ]

    result = sm.match_candidates_batch(candidates, batch_size=2)

    assert result["c1"]["coincide"] is True
    assert result["c1"]["confianza"] == 0.95
    assert result["c1"]["error"] is None

    assert result["c2"]["coincide"] is False
    assert result["c2"]["confianza"] == 0.90
    assert result["c2"]["error"] is None


def test_invalid_confidence_is_rejected(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")

    class FakeMessage:
        content = json.dumps({
            "resultados": [
                {
                    "id": "c1",
                    "coincide": True,
                    "confianza": 1.5,
                }
            ]
        })

    class FakeCompletions:
        def create(self, **kwargs):
            return type(
                "FakeResponse",
                (),
                {
                    "choices": [
                        type(
                            "FakeChoice",
                            (),
                            {"message": FakeMessage()},
                        )()
                    ]
                },
            )()

    class FakeClient:
        def __init__(self, **kwargs):
            self.chat = type(
                "FakeChat",
                (),
                {"completions": FakeCompletions()},
            )()

    monkeypatch.setattr(sm, "OpenAI", FakeClient)

    result = sm.match_candidates_batch([
        {
            "id": "c1",
            "texto1": "Cláusula A",
            "texto2": "Cláusula B",
        }
    ])

    assert result["c1"]["coincide"] is False
    assert result["c1"]["confianza"] == 0.0
    assert result["c1"]["error"] == "Confianza fuera del rango permitido"


def test_api_exception_does_not_confirm_matches(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")

    class FakeCompletions:
        def create(self, **kwargs):
            raise RuntimeError("Error simulado")

    class FakeClient:
        def __init__(self, **kwargs):
            self.chat = type(
                "FakeChat",
                (),
                {"completions": FakeCompletions()},
            )()

    monkeypatch.setattr(sm, "OpenAI", FakeClient)

    candidates = [
        {
            "id": "c1",
            "texto1": "Texto original",
            "texto2": "Texto modificado",
        }
    ]

    result = sm.match_candidates_batch(candidates)

    assert result["c1"]["coincide"] is False
    assert result["c1"]["confianza"] == 0.0
    assert "RuntimeError" in result["c1"]["error"]


def test_empty_text_is_not_sent_to_api(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")

    def unexpected_client(**kwargs):
        raise AssertionError("No debería crear el cliente para textos vacíos")

    monkeypatch.setattr(sm, "OpenAI", unexpected_client)

    result = sm.match_candidates_batch([
        {
            "id": "c1",
            "texto1": " ",
            "texto2": "Texto válido",
        }
    ])

    assert result["c1"]["coincide"] is False
    assert result["c1"]["error"] == "Uno de los fragmentos está vacío"