from flask import Flask, jsonify, request, send_from_directory

from rag.answer import answer

app = Flask(__name__)


@app.get("/")
def index():
    return send_from_directory("static", "index.html")


@app.post("/ask")
def ask():
    return jsonify(answer(request.json["question"]))
