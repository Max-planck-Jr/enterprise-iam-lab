# Integrate a web app with Okta

[Project overview](../README.md) · [NovaBank example](employee-portal.md) · [Provisioning a workforce identity](okta-provisioning.md)

Start with the target application's SSO settings or integration documentation. Find out which protocol it supports and which URL receives the sign-in response. Use the [NovaBank walkthrough](employee-portal.md) for a working example of a server-side web app that grants different access to employees and Finance users.

## 1. Choose the integration

| Target application | What to select in Okta | What to collect before setup |
| --- | --- | --- |
| SaaS app with a catalog integration | **Applications → Browse App Catalog**. Select the vendor's integration and follow its setup instructions. | Vendor tenant URL, supported sign-in method, and an app administrator. |
| Server-side web app, including a SPA with a backend that owns the sign-in callback and session | **Create App Integration → OIDC → Web Application**. | App callback URI and a server-side location for the client credentials. |
| Browser-only single-page app | **Create App Integration → OIDC → Single-Page Application**. | Callback URI, browser origin if needed, and the application's OIDC client library settings. |
| App with SAML 2.0 sign-in | **Create App Integration → SAML 2.0**, or use the catalog integration when available. | ACS URL, SP Entity ID, expected NameID format, and required attributes. |
| Dashboard shortcut to an app with its own sign-in | **Browse App Catalog → Bookmark App**. | The target URL employees can reach. The tile opens the target's existing sign-in page. |
| Background job calling the Okta Management API | **Create App Integration → API Services**. | A signing key, Okta API scopes, and delegated admin permissions for the actions the job needs. |

A frontend framework such as React can fit either OIDC row. The **client that receives the callback and manages the session** determines the registration type. Pick the method supported by the application before provisioning accounts or assigning roles. [Okta OIDC app setup](https://developer.okta.com/docs/guides/create-an-app-integration/openidconnect/main/) · [Bookmark apps](https://help.okta.com/en-us/Content/Topics/Apps/apps-create-bookmark.htm) · [Okta service apps](https://developer.okta.com/docs/guides/implement-oauth-for-okta-serviceapp/main/)

## 2. Configure sign-in on both sides

### OIDC web application

1. In Okta, choose **Web Application**, enable **Authorization Code**, and register the exact **Sign-in redirect URI** served by your app. For NovaBank it is `http://localhost:8082/oidc/callback`. For another app, use its own callback path, hostname, port, and scheme.
2. Select the client authentication method supported by the server library. NovaBank uses **Client secret** with `client_secret_basic`. Copy the generated Client ID and secret from **General → Client Credentials** into the app's server-side configuration.
3. In the application, configure the issuer, Client ID, callback, and client authentication. Use an OIDC library that handles the code exchange, state, nonce, PKCE, and ID token validation. The app creates its session after validating the token. [Okta web sign-in guide](https://developer.okta.com/docs/guides/sign-into-web-app-redirect/main/)

### Browser-only OIDC app

1. Choose **Single-Page Application** in Okta and register the exact callback URI. Use **Authorization Code with PKCE** and **None** for client authentication.
2. In your browser SDK, configure the issuer, public Client ID, and callback. Keep client secrets out of browser configuration. Configure a Trusted Origin if the SDK uses cross-origin requests that require it. [Okta SPA configuration](https://developer.okta.com/docs/guides/sign-into-spa-redirect/main/)

For an OIDC session, start with the issuer your integration expects. NovaBank uses the org issuer, such as `https://your-demo-org.okta.com`. If an application also needs an access token for **its own API**, use a custom authorization server supported by your Okta tenant and configure the API to validate that server's issuer, audience, and required scopes. The NovaBank example uses a verified ID token for application sign-in and the local session for access checks. [Okta authorization servers](https://developer.okta.com/docs/concepts/auth-servers/)

### SAML application

1. In Okta, choose **SAML 2.0**. Set **Single sign-on URL** to the application's ACS URL and **Audience URI** to its SP Entity ID. Configure NameID and any attributes using the application's requirements.
2. Under **Sign On**, obtain Okta's IdP metadata or the equivalent issuer, SSO URL, and signing certificate. Configure those values on the service provider. Confirm the application validates the expected signature, issuer, and audience before creating a session. [Okta SAML setup](https://help.okta.com/oag/en-us/content/topics/access-gateway/add-app-saml-pass-thru-add-okta.htm)

For a catalog app, follow the vendor-specific settings for the listed protocol. For a Bookmark App, enter the target URL and continue to group assignment. [Okta Bookmark setup](https://help.okta.com/en-us/Content/Topics/Apps/apps-create-bookmark.htm)

## 3. Assign users and map access

1. Create or choose the Okta group that represents eligibility to sign in. In the Okta integration, go to **Assignments → Assign → Assign to Groups**, select the group, and click **Done**.
2. If the app has privileged functionality, configure the group or role claim it expects in the ID token or the equivalent SAML attribute. Agree on the exact claim name and values. Publish only the entries the app uses and check the claim inside the app at the protected route or API.
3. Verify both operations with a test user. Confirm that Okta shows the user assigned to the app through group membership and that the app grants the expected role after sign-in. Account provisioning or removal in the target application follows its own supported lifecycle integration, such as SCIM when available.

NovaBank assigns the app through **Workforce Baseline** and sends the **Finance Reporting** group in the ID token to authorize the report after approval. [NovaBank access walkthrough](employee-portal.md#3-assign-the-workforce-group-to-the-app) · [Okta app assignments](https://help.okta.com/en-us/Content/Topics/Apps/apps-assign-applications.htm)

## 4. Verify direct sign-in, then the dashboard tile

1. Open the app directly in a private window and sign in as an assigned test user. Verify the callback and session.
2. Test an unassigned user, then test an assigned user who lacks the privileged role. Confirm that access is denied at the appropriate step. Grant the additional role through the approved workflow and repeat with a fresh session.
3. For an OIDC dashboard tile, set **Login initiated by → Either Okta or App**, choose **Redirect to app to initiate login (OIDC compliant)**, set the **Initiate login URI** to the route that starts sign-in, and make the application icon visible. Keep the **Sign-in redirect URI** on the callback. Test from the End-User Dashboard as an assigned user.
4. If Okta displays an **App Embed Link**, you can share it as another way to launch the same integration. For any tile or embed link, the user's browser must be able to reach the application. `localhost` points to the machine opening the link.

[Okta OIDC tile settings](https://developer.okta.com/docs/guides/create-an-app-integration/openidconnect/main/) · [Okta App Embed Links](https://help.okta.com/en-us/Content/topics/apps/apps-show-embed-links.htm)

| Problem | First check |
| --- | --- |
| Okta says a service client cannot access `/authorize` | Compare the app's configured Client ID with the intended OIDC registration. A background service has its own client. |
| Okta reports an invalid callback | Compare the exact URI sent in the request with the allowed sign-in redirect URI on that registration. |
| User signs in but lacks a feature | Verify the user's current assignment, the exact claim or attribute value, and the app's role mapping. Start with a fresh session. |
| Dashboard tile is missing | Check app assignment, login initiation, and icon visibility. Test as the assigned user. |
