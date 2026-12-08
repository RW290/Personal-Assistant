// Face ID unlock: a passkey's PRF extension gives the same secret every time for the same salt, and only with Face ID.

export function toB64(buffer) {
  const bytes = new Uint8Array(buffer);
  let text = "";
  for (const byte of bytes) text += String.fromCharCode(byte);
  return btoa(text).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function fromB64(text) {
  const plain = atob(text.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (text.length % 4)) % 4));
  return Uint8Array.from(plain, (ch) => ch.charCodeAt(0));
}

const random = (n) => crypto.getRandomValues(new Uint8Array(n));

export function passkeysWork() {
  return typeof window.PublicKeyCredential !== "undefined";
}

export async function prfSecret(credentialId, salt) {
  const found = await navigator.credentials.get({
    publicKey: {
      challenge: random(32),
      allowCredentials: [{ type: "public-key", id: fromB64(credentialId) }],
      userVerification: "required",
      extensions: { prf: { eval: { first: fromB64(salt) } } },
    },
  });
  const secret = found.getClientExtensionResults().prf?.results?.first;
  if (!secret) throw new Error("This passkey didn't give a secret. Face ID unlock needs iOS 18.4 or later.");
  return toB64(secret);
}

export async function newPasskey(salt) {
  const made = await navigator.credentials.create({
    publicKey: {
      rp: { name: "Personal Assistant" },
      user: { id: random(16), name: "assistant-lock", displayName: "Personal Assistant lock" },
      challenge: random(32),
      pubKeyCredParams: [
        { type: "public-key", alg: -7 },
        { type: "public-key", alg: -257 },
      ],
      authenticatorSelection: { residentKey: "required", userVerification: "required" },
      extensions: { prf: { eval: { first: fromB64(salt) } } },
    },
  });
  const credentialId = toB64(made.rawId);
  const result = made.getClientExtensionResults().prf;
  if (result?.results?.first) return { credentialId, prf: toB64(result.results.first) };
  if (result && result.enabled === false) {
    throw new Error("This passkey can't unlock notes. Face ID unlock needs iOS 18.4 or later with iCloud Keychain.");
  }
  return { credentialId, prf: await prfSecret(credentialId, salt) };
}
