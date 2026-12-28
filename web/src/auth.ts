// Sign-in with Microsoft Entra. The page asks for one token per service, and each service checks
// its own. Whole-page redirects only: no pop-ups and no hidden frames.
import {
  CacheLookupPolicy,
  InteractionRequiredAuthError,
  PublicClientApplication,
  type AccountInfo,
} from "@azure/msal-browser";
import { config, type Service } from "./config";

let client: PublicClientApplication | null = null;
let account: AccountInfo | null = null;

/** Finish a sign-in that is under way. Returns the person's name, or null if nobody is signed in. */
export async function start(): Promise<string | null> {
  if (!config) return "Local development";
  client = new PublicClientApplication({
    auth: {
      clientId: config.clientId,
      authority: `https://login.microsoftonline.com/${config.tenantId}`,
      redirectUri: `${location.origin}/`,
      postLogoutRedirectUri: `${location.origin}/`,
    },
    cache: { cacheLocation: "sessionStorage" }, // gone when the tab closes
  });
  await client.initialize();
  const back = await client.handleRedirectPromise({ navigateToLoginRequestUrl: false });
  account = back?.account ?? client.getAllAccounts()[0] ?? null;
  // Go back to the screen the person was on. Only a screen of this page is accepted.
  if (back) history.replaceState(null, "", back.state?.startsWith("#/") ? back.state : "#/");
  return account ? (account.name ?? account.username) : null;
}

export async function signIn(): Promise<void> {
  // Any one service will do here. Tokens for the others then need no further questions.
  await client?.loginRedirect({ scopes: [config!.apis.ops.scope], state: location.hash });
}

export async function signOut(): Promise<void> {
  await client?.logoutRedirect({ account });
}

export async function token(service: Service): Promise<string | null> {
  if (!config || !client || !account) return null;
  const scopes = [config.apis[service].scope];
  try {
    const got = await client.acquireTokenSilent({
      scopes,
      account,
      cacheLookupPolicy: CacheLookupPolicy.AccessTokenAndRefreshToken,
    });
    return got.accessToken;
  } catch (err) {
    if (!(err instanceof InteractionRequiredAuthError)) throw err;
    await client.acquireTokenRedirect({ scopes, account, state: location.hash });
    return new Promise(() => {}); // the browser is leaving this page
  }
}
