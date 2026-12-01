
import asyncio
import os

from dotenv import load_dotenv
from openai import AsyncOpenAI
from ragas.llms import llm_factory
from ragas.metrics.collections import Faithfulness

load_dotenv()


async def main():
    cliente = AsyncOpenAI(
        api_key=os.getenv("OPENROUTER_API_KEY"),
        base_url=os.getenv(
            "OPENROUTER_BASE_URL",
            "https://openrouter.ai/api/v1",
        ),
        timeout=180,
        max_retries=2,
    )

    try:
        modelo = os.getenv(
            "RAGAS_EVALUATOR_MODEL",
            "deepseek/deepseek-v3.2",
        )

        llm = llm_factory(
            modelo,
            provider="openai",
            client=cliente,
        )

        evaluador = Faithfulness(llm=llm)

        resultado = await evaluador.ascore(
            user_input=(
                "¿Cuál es el límite de responsabilidad "
                "establecido por 2Ring?"
            ),
            response=(
                "La responsabilidad máxima de 2Ring "
                "se limita a 100 dólares estadounidenses."
            ),
            retrieved_contexts=[
                (
                    "SUBSCRIBER AGREES THAT 2RING'S "
                    "MAXIMUM LIABILITY TO SUBSCRIBER "
                    "WILL NOT EXCEED IN THE AGGREGATE "
                    "ONE HUNDRED U.S. DOLLARS (USD 100)."
                )
            ],
        )

        print("\nEVALUACIÓN RAGAS")
        print("-------------------------")
        print("Modelo evaluador:", modelo)
        print("Métrica: Faithfulness")
        print("Puntuación:", resultado.value)

    finally:
        await cliente.close()


if __name__ == "__main__":
    asyncio.run(main())
