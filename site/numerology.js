// Same rule as lotto_lab/numerology.py; tests/test_numerology.py pins the outputs both must give.
// Runs only in the browser: the birth date is never sent anywhere.

const digitRoot = (n) => {
  while (n > 9) n = String(n).split("").reduce((a, c) => a + Number(c), 0);
  return n;
};
const digitSum = (iso) => iso.replaceAll("-", "").split("").reduce((a, c) => a + Number(c), 0);
const parse = (iso) => {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d));
};

export const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

export function thaiWeekday(iso) {
  return parse(iso).getUTCDay() + 1; // Sunday = 1 ... Saturday = 7
}

export function numbers(birthIso, drawIso) {
  const lp = digitRoot(digitSum(birthIso));
  const wd = thaiWeekday(birthIso);
  const bd = digitRoot(Number(birthIso.slice(8, 10)));
  const dn = digitRoot(digitSum(drawIso));
  const seq = [
    [lp, "life"], [wd, "weekday"], [bd, "day"], [dn, "draw"],
    [(lp + dn) % 10, "life+draw"], [(wd * bd) % 10, "weekday×day"], [(lp * dn + wd) % 10, "life×draw+weekday"],
  ];
  const core = [];
  for (const [x, why] of seq) if (!core.some((c) => c.d === x % 10)) core.push({ d: x % 10, why });
  let x = seq.at(-1)[0], k = seq.length;
  while (core.length < 5) {
    x = (7 * x + k) % 10;
    k += 1;
    if (!core.some((c) => c.d === x)) core.push({ d: x, why: "sequence" });
  }
  const c5 = core.slice(0, 5);
  const s = c5.map((c) => c.d).join("");
  const sum = c5.reduce((a, c) => a + c.d, 0);
  return {
    lifePath: lp, weekday: wd, birthDay: bd, drawNumber: dn,
    core: c5,
    six: s + String(sum % 10),
    three: [0, 1, 2, 3, 4].map((i) => s[i] + s[(i + 1) % 5] + s[(i + 2) % 5]),
    two: [0, 1, 2, 3, 4].map((i) => s[i] + s[(i + 1) % 5]),
  };
}

const SIGNS = [
  ["Capricorn", "Earth", 1, 19], ["Aquarius", "Air", 2, 18], ["Pisces", "Water", 3, 20], ["Aries", "Fire", 4, 19],
  ["Taurus", "Earth", 5, 20], ["Gemini", "Air", 6, 20], ["Cancer", "Water", 7, 22], ["Leo", "Fire", 8, 22],
  ["Virgo", "Earth", 9, 22], ["Libra", "Air", 10, 22], ["Scorpio", "Water", 11, 21], ["Sagittarius", "Fire", 12, 21],
];

export function zodiac(birthIso) {
  const m = Number(birthIso.slice(5, 7)), d = Number(birthIso.slice(8, 10));
  const [sign, element, , last] = SIGNS[m - 1];
  if (d <= last) return { sign, element };
  const [nsign, nelement] = SIGNS[m % 12];
  return { sign: nsign, element: nelement };
}
