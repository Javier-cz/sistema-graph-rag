from backend.services import version_comparator as vc


def test_compare_chunks_empty_inputs():
    assert vc.compare_chunks([], []) == []


def test_exact_match_does_not_report_change(monkeypatch):
    def unexpected_similarity(*args, **kwargs):
        raise AssertionError("No debe calcular similitud para coincidencias exactas")

    monkeypatch.setattr(vc, "calculate_combined_similarity", unexpected_similarity)

    result = vc.compare_chunks(
        ["El plazo de pago es de 15 días."],
        ["El plazo de pago es de 15 días."]
    )

    assert result == []


def test_added_chunk(monkeypatch):
    monkeypatch.setattr(
        vc,
        "calculate_combined_similarity",
        lambda *args, **kwargs: {
            "textual": 0.0,
            "semantic": 0.0,
            "combined": 0.0,
        },
    )

    result = vc.compare_chunks(
        [],
        ["Se incorpora una nueva obligación contractual."]
    )

    assert len(result) == 1
    assert result[0]["tipo"] == "AGREGADA"
    assert result[0]["texto_version2"] == "Se incorpora una nueva obligación contractual."


def test_deleted_chunk(monkeypatch):
    monkeypatch.setattr(
        vc,
        "calculate_combined_similarity",
        lambda *args, **kwargs: {
            "textual": 0.0,
            "semantic": 0.0,
            "combined": 0.0,
        },
    )

    result = vc.compare_chunks(
        ["Se elimina la obligación de presentar un informe mensual."],
        []
    )

    assert len(result) == 1
    assert result[0]["tipo"] == "ELIMINADA"
    assert result[0]["texto_version1"] == "Se elimina la obligación de presentar un informe mensual."


def test_modified_chunk_with_simulated_similarity(monkeypatch):
    monkeypatch.setattr(
        vc,
        "calculate_combined_similarity",
        lambda *args, **kwargs: {
            "textual": 0.8,
            "semantic": 0.9,
            "combined": 0.865,
        },
    )

    result = vc.compare_chunks(
        ["El plazo de pago es de 15 días."],
        ["El plazo de pago es de 30 días."]
    )

    assert len(result) == 1
    assert result[0]["tipo"] == "MODIFICADA"
    assert result[0]["texto_version1"] == "El plazo de pago es de 15 días."
    assert result[0]["texto_version2"] == "El plazo de pago es de 30 días."
