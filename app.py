from flask import Flask, request
app = Flask(__name__)

@app.route("/webhook", methods=["POST"])
def webhook():
    print(request.headers)
    print(request.get_data(as_text=True))
    return "ok", 200