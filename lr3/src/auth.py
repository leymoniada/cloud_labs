# uid користувача з ID token: токен перевіряє сам Firebase Authentication (accounts:lookup).
import base64
import json
import time

from workers import Response, fetch

AUTH_URL = "https://identitytoolkit.googleapis.com/v1"   # env.AUTH_URL — лише в тестах викладача


# (uid, None) або (None, відповідь 401).
async def user_from_request(request, env):
    id_token = (request.headers.get("authorization") or "").removeprefix("Bearer ")
    url = f"{getattr(env, 'AUTH_URL', None) or AUTH_URL}/accounts:lookup?key={env.FIREBASE_API_KEY}"
    r = await fetch(url, method="POST", headers={"content-type": "application/json"},
                    body=json.dumps({"idToken": id_token}))
    data = json.loads(await r.text())
    error = data.get("error", {}).get("message")
    if r.status == 200:
        # Строк lookup не перевіряє: exp береться з вмісту токена, підпис якого Firebase уже перевірив.
        exp = json.loads(base64.urlsafe_b64decode(id_token.split(".")[1] + "=="))["exp"]
        if exp > time.time():
            return data["users"][0]["localId"], None   # localId — uid користувача
        error = "строк дії минув"
    return None, Response(json.dumps({"error": f"потрібен дійсний ID token: {error}"}, ensure_ascii=False),
                          status=401, headers={"content-type": "application/json", "cache-control": "no-store"})
