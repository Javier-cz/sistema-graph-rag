
from backend.services.postgresql_service import PostgreSQLService
from backend.services.comparison_rag import consultar_comparacion

servicio = PostgreSQLService()

try:
    comparaciones = servicio.listar_comparaciones(limite=1)

    if not comparaciones:
        raise ValueError("No hay comparaciones guardadas.")

    comparacion_id = comparaciones[0]["id"]

    comparacion = servicio.obtener_comparacion(
        comparacion_id
    )

finally:
    servicio.close()

resultado = consultar_comparacion(
    comparacion=comparacion,
    pregunta=(
        "¿Qué diferencias existen en las obligaciones "
        "de los usuarios entre ambas versiones?"
    ),
)

print("\nPREGUNTA:")
print(resultado["pregunta"])

print("\nRESPUESTA:")
print(resultado["respuesta"])

print("\nFRAGMENTOS RECUPERADOS:")
print(len(resultado["contextos"]))

print("\nESTADO DE REFERENCIA:")
print(resultado["estado_referencia"])
