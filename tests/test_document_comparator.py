from backend.services.document_comparator import summarize_change_counts


def test_counts_identified_and_pending_changes():
    changes = [
        {
            "analisis": {
                "elemento_afectado": "Plazo de pago",
                "descripcion": "El plazo cambia de 15 a 30 días.",
            }
        },
        {
            "analisis": {
                "elemento_afectado": "No determinado",
                "descripcion": "No se pudo determinar el significado semántico.",
            }
        },
        {
            "analisis": {
                "elemento_afectado": "Importe de la multa",
                "descripcion": "El importe aumenta.",
            }
        },
    ]

    result = summarize_change_counts(changes)

    assert result == {
        "total_conservados": 3,
        "total_identificados": 2,
        "total_pendientes_revision": 1,
    }


def test_counts_missing_analysis_as_pending():
    result = summarize_change_counts([{}])

    assert result == {
        "total_conservados": 1,
        "total_identificados": 0,
        "total_pendientes_revision": 1,
    }


def test_counts_empty_list():
    result = summarize_change_counts([])

    assert result == {
        "total_conservados": 0,
        "total_identificados": 0,
        "total_pendientes_revision": 0,
    }
