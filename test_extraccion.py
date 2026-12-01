from backend.services.knowledge_extractor import llamar_ollama

texto = """
La plataforma recopila datos personales del usuario
para proporcionar sus servicios.

El usuario puede cancelar su suscripción en cualquier
momento desde la configuración de su cuenta.

La plataforma almacena los datos personales
en sus sistemas.

El usuario debe mantener sus credenciales
de acceso protegidas.
"""

resultado = llamar_ollama(texto)

print("\nRESULTADO:")
print("Entidades:", len(resultado.get("entidades", [])))
print("Relaciones:", len(resultado.get("relaciones", [])))
print(resultado)