import os
import time
import base64
from flask import Flask, render_template, request, jsonify, send_from_directory
from google import genai
from google.genai import types

app = Flask(__name__)

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")

if GEMINI_API_KEY:
    client = genai.Client(api_key=GEMINI_API_KEY)
    system_instruction = (
        "Sən Zaza AI Helper adlı köməkçisən. "
        "İstifadəçilərə həmişə səmimi, aydın və Azərbaycan dilində cavab ver."
    )
    config = types.GenerateContentConfig(
        system_instruction=system_instruction
    )
else:
    client = None


def get_ai_response(contents):
    if not client:
        return "GEMINI_API_KEY mühit dəyişəni (Environment Variable) təyin edilməyib.", 500

    # Əsas modeldən başlayaraq sıxlıq (503) olarsa digər modelləri yoxlayır
    models_to_try = [
        "gemini-3.8-flash",
        "gemini-3.8-flash-lite",
        "gemini-3.8-pro"
    ]

    last_error = ""
    had_503 = False

    for model_name in models_to_try:
        max_retries = 2
        for attempt in range(max_retries):
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=config
                )
                text = getattr(response, "text", None)
                if text and text.strip():
                    return text, 200
                last_error = "Modeldən boş cavab qayıtdı."
                break

            except Exception as e:
                last_error = str(e)
                print(f"[Gemini Error | {model_name} | attempt {attempt + 1}]: {last_error}")

                if "503" in last_error or "UNAVAILABLE" in last_error:
                    had_503 = True
                    if attempt < max_retries - 1:
                        time.sleep(1.0 * (attempt + 1))
                        continue
                # Model tapılmasa (404) və ya yüklənmə (503) bitdisə növbəti modelə keç
                break

    if "429" in last_error or "RESOURCE_EXHAUSTED" in last_error or "quota" in last_error.lower():
        return "API sorğu limiti (quota/rate limit) dolub. Biraz gözləyib yenidən cəhd edin.", 429

    if "API_KEY_INVALID" in last_error or "401" in last_error or "403" in last_error:
        return "GEMINI_API_KEY yanlışdır və ya icazəsi yoxdur.", 401

    if had_503:
        return "Hal-hazırda modellərdə müvəqqəti sıxlıq var. 5-10 saniyə gözləyib yenidən yaz.", 503

    return f"AI cavab verə bilmədi: {last_error[:250]}", 500


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/sw.js")
def service_worker():
    sw_path = os.path.join(app.root_path, "sw.js")
    if os.path.exists(sw_path):
        return send_from_directory(app.root_path, "sw.js", mimetype="application/javascript")
    return "", 404


@app.route("/chat", methods=["POST"])
def chat():
    if not client:
        return jsonify({
            "response": "API Key is not configured. Please check your GEMINI_API_KEY environment variable."
        }), 500

    data = request.get_json(silent=True) or {}
    user_message = (data.get("message") or "").strip()
    file_data = data.get("file_data")
    file_type = data.get("file_type")

    contents = []

    if file_data and file_type:
        try:
            if "," in file_data:
                file_data = file_data.split(",", 1)[1]
            raw_bytes = base64.b64decode(file_data)
            contents.append(
                types.Part.from_bytes(
                    data=raw_bytes,
                    mime_type=file_type
                )
            )
        except Exception as e:
            print(f"File processing error: {e}")
            return jsonify({"response": "Göndərilən faylı oxumaq mümkün olmadı."}), 400

    if user_message:
        contents.append(user_message)

    if not contents:
        return jsonify({"response": "Zəhmət olmasa mesaj yazın və ya fayl əlavə edin."}), 400

    ai_response_text, status_code = get_ai_response(contents)
    return jsonify({"response": ai_response_text}), status_code


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug_mode = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    app.run(host="0.0.0.0", port=port, debug=debug_mode)
