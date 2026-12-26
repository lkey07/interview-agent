import json

from openai import OpenAI

from .store import search

client = OpenAI()

PROMPT = """Answer the question with the manuals below.

{context}

Question: {question}
Reply as JSON: {{"answer": "...", "sources": ["..."]}}"""


def answer(question: str) -> dict:
    passages = search(question)
    context = "\n\n".join(passage["text"] for passage in passages)
    reply = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": PROMPT.format(context=context, question=question)}],
    )
    return json.loads(reply.choices[0].message.content)
