// Second addresses (10 Dec 2026). Homies, via the owner, on WhatsApp chat 190: some corner buildings
// have two addresses, and a tenant sometimes gives the one OXS does not use. "השניים 23 גבעתיים" is
// "ארלוזורוב 13(ב) רמת גן" in OXS, a corner building on the line between the two cities. Michael
// could not find the street, so the ticket the tenant said yes to was not opened, and a person
// opened it by hand.
//
// Each entry is the other address as a tenant writes it, and the building as `buildings` holds it
// (OXS's street, number and city). matchBuilding() in index.ts resolves an entry to that building
// before anything else, so every tool that takes an address (open_request, verify_address,
// get_balance, get_request_status) knows it, on WhatsApp and on the phone line, and the ticket and
// its OXS call go on the building as OXS has it. open_request and verify_address also tell the
// agent to name the address Homies uses, so the tenant hears which address we have for them.
//
// Homies sends the rest of their corner buildings; each is one entry here. Pure, so
// scripts/check_addresses.test.ts runs it under plain Node.

export type SecondAddress = {
  /** The other address's street, then any other spelling of it a tenant may write. */
  streets: string[];
  /** Its house number, as a standalone token ("23"). */
  number: string;
  city: string;
  /** The building as OXS has it: the street, number and city of one `buildings` row. */
  is: { street: string; number: string; city: string };
};

export const SECOND_ADDRESSES: SecondAddress[] = [
  // Homies, 10 Dec (chat 190): "הכתובת הזאת מזוהה אצלנו כ'ארלוזורוב 13(ב) רמת גן'".
  { streets: ["השניים", "השנים"], number: "23", city: "גבעתיים",
    is: { street: "ארלוזורוב", number: "13", city: "רמת גן" } },
];

/**
 * The second address a sentence names, if any: one of its streets inside the sentence (a Hebrew
 * preposition may be glued on, "בהשניים 23") and its number as a standalone token, the way
 * matchBuilding() reads a street and a number. `norm` is index.ts's own, so both sides compare
 * alike; a street of two letters or fewer never matches, as a glued preposition is no street.
 */
export function secondAddressIn(
  said: unknown, norm: (s: unknown) => string, list: SecondAddress[] = SECOND_ADDRESSES,
): SecondAddress | null {
  const s = norm(said);
  if (!s) return null;
  const tokens = new Set(s.split(/[\s,.]+/).filter(Boolean));
  for (const a of list) {
    if (!tokens.has(a.number)) continue;
    if (a.streets.some((st) => { const n = norm(st); return n.length > 2 && s.includes(n); })) return a;
  }
  return null;
}

/** The other address as the agent may say it: "השניים 23, גבעתיים". */
export function secondAddressText(a: SecondAddress): string {
  return `${a.streets[0]} ${a.number}, ${a.city}`;
}

/**
 * What the agent is told when the address it was given is a second address. English, with only the
 * two addresses in Hebrew, so there is no sentence to copy (the convention of every note here).
 */
export function secondAddressNote(a: SecondAddress, building: string, filed: boolean): string {
  return `The address they gave, ${secondAddressText(a)}, is the second address of a corner building that `
    + `Homies knows as ${building}`
    + (filed ? `, and the ticket is filed on ${building}. Tell them, in your own words and in the same reply, `
             : `. When you name their building to them, name ${building}, and tell them in your own words `)
    + `that ${building} is the address we have for their building, the same building as ${secondAddressText(a)}.`;
}
