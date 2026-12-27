// Усі перевірки кроку 2.4 однією командою: node --env-file=.dev.vars check.mjs <адреса API>
const base = process.argv[2];
const auth = { authorization: `Bearer ${process.env.ADMIN_TOKEN}` };   // токен з .dev.vars, на екран не друкується
const json = { "content-type": "application/json" };
// Тіло з помилкою: frame_cm рядок замість числа.
const badBike = { code: "B-999", kind: "міський", frame_cm: "50", hourly_rate: 100, in_service: false, last_service: "2026-10-01" };

// Назва перевірки, очікуваний код, метод, адреса, решта параметрів fetch.
const checks = [
  ["запит 1, перша сторінка", 200, "GET", "/api/bikes?kind=гірський&limit=2"],
  ["запит 1, друга сторінка", 200, "GET", "/api/bikes?kind=гірський&limit=2&offset=2"],
  ["запит 2, місяць з орендами", 200, "GET", "/api/bikes/stats?bike_id=2&month=2026-03"],
  ["запит 2, місяць без оренд", 200, "GET", "/api/bikes/stats?bike_id=2&month=2020-01"],
  ["один велосипед", 200, "GET", "/api/bikes/2"],
  ["запит 3 без параметра: усі оренди", 200, "GET", "/api/bikes/2/rentals"],
  ["запит 3, довші за 150 хв", 200, "GET", "/api/bikes/2/rentals?min_minutes=150"],
  ["запис без токена", 401, "POST", "/api/bikes"],
  ["запис з полем не того типу", 400, "POST", "/api/bikes", { headers: { ...auth, ...json }, body: JSON.stringify(badBike) }],
  ["велосипеда немає", 404, "GET", "/api/bikes/999999"],
  ["запит 1 без обов'язкового kind", 400, "GET", "/api/bikes?limit=2"],
  ["метод, якого немає", 405, "DELETE", "/api/bikes/2"],
];

let passed = 0;
for (const [name, expected, method, path, options] of checks) {
  const r = await fetch(base + path, { method, ...options });
  const h = (header) => r.headers.get(header) ?? "-";
  const ok = r.status === expected;
  if (ok) passed++;
  console.log(`${ok ? "OK  " : "FAIL"} ${name}: ${method} ${path}`);
  console.log(`${r.status} cache-control: ${h("cache-control")} x-read-count: ${h("x-read-count")}`);
  console.log(await r.text() + "\n");
}
console.log(`Пройшло ${passed} з ${checks.length}`);
