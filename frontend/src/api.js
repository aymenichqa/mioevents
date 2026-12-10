const BASE = import.meta.env.VITE_API_BASE ?? "/api";

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function parse(response) {
  let body = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  if (!response.ok) {
    if (response.status === 401) {
      throw new ApiError("Clé d'accès refusée. Vérifie la clé saisie.", 401);
    }
    const detail = body && body.detail ? body.detail : `Erreur ${response.status}`;
    throw new ApiError(detail, response.status);
  }
  return body;
}

export async function getJson(path, key) {
  let response;
  try {
    response = await fetch(BASE + path, { headers: { "x-api-key": key } });
  } catch {
    throw new ApiError("API injoignable. Vérifie que le service tourne.", 0);
  }
  return parse(response);
}

export async function postJson(path, key, body) {
  let response;
  try {
    response = await fetch(BASE + path, {
      method: "POST",
      headers: { "x-api-key": key, "content-type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("API injoignable. Vérifie que le service tourne.", 0);
  }
  return parse(response);
}
