// Заповнює базу даних через API: node seed.mjs <адреса API> <кількість записів>
// Велосипеди належать користувачу, чий ID token у змінній оточення ID_TOKEN.
const base = process.argv[2];                     // перший аргумент після назви скрипту
const count = Number(process.argv[3] ?? 15);      // другий аргумент; без нього 15 (В02)
const KINDS = ["міський", "гірський", "електро", "дитячий"];
const two = (n) => String(n).padStart(2, "0");    // 3 → "03"

// POST з ID token; будь-яка відповідь, крім 201, зупиняє скрипт з текстом помилки.
async function post(path, body) {
  const r = await fetch(base + path, {
    method: "POST",
    headers: { authorization: `Bearer ${process.env.ID_TOKEN}`, "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  if (r.status !== 201) throw new Error(`${path}: ${r.status} ${await r.text()}`);
  return r.json();                                // створений запис разом з id
}

// Значення обчислюються з номера запису i (% дає остачу від ділення), тож дані щоразу однакові.
for (let i = 1; i <= count; i++) {
  const rate = 20 + ((i * 37) % 381);             // ціна години: 20…400
  const bike = await post("/api/bikes", {
    code: `B-${String(i).padStart(3, "0")}`,      // B-001, B-002, …
    kind: KINDS[i % 4],                           // типи по колу
    frame_cm: 30 + ((i * 5) % 36),                // 30…65
    hourly_rate: rate,
    in_service: i % 3 === 0,                      // кожен третій велосипед на обслуговуванні
    last_service: `2026-${two(1 + (i % 12))}-10`,
  });
  for (let k = 0; k < 3; k++) {                   // три оренди на велосипед: дві в одному місяці, третя в наступному
    const minutes = 30 + ((i * 47 + k * 55) % 300);   // 30…329
    await post(`/api/bikes/${bike.id}/rentals`, {
      started_at: `2026-${two(1 + ((i + (k === 2 ? 1 : 0)) % 12))}-${two(5 + k * 7)}T10:00:00Z`,
      minutes,
      amount: Math.round((rate * minutes / 60) * 100) / 100,   // ціна години × години, до копійок
    });
  }
}
console.log(`створено ${count} велосипедів і ${count * 3} оренд`);
