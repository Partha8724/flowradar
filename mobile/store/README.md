# Publishing the FlowRadar Android app in app stores

Everything a store asks for, in one place. Text for the listing is in `listing/en-US/`, pictures in `images/`.
Steps that need the owner (accounts, fees, identity checks, signing key, submitting) are marked **You**.

## What is ready in the code

- **Android 16 (API level 36)**: Google Play has required this for new apps and updates since 31 August 2026.
  The app now uses Capacitor 8, which targets API 36, and keeps the top bar clear of the status bar now that
  Android draws apps edge to edge.
- **Signed store file (AAB)**: once the four signing secrets below exist, every build on `main` makes
  `FlowRadar.aab` (for stores) next to `FlowRadar.apk` (for the website). Download it from
  GitHub > Actions > "Android app" > the latest run > Artifacts > FlowRadar-android.
  The AAB is not put on the public release page.
- **Privacy policy**: https://flowradar.dpdns.org/privacy (now covers accounts and how to delete them).
- **Account deletion**: Your account > Delete my account (in the app and on the website), and a public page
  for the store form: https://flowradar.dpdns.org/delete-account
- **Listing text and pictures**: `listing/en-US/*.txt`, `images/icon-512.png`, `images/feature-graphic-1024x500.png`,
  `images/phone-1..3.png` (phone screenshots of the live app).

## 1. Make the signing key (once) — **You**

Stores identify the app by its signing key. Make one upload key and keep it forever (lose it and Google can reset
the upload key, but other stores may not). On your own computer, with Java installed:

```
keytool -genkeypair -v -keystore flowradar-upload.jks -alias flowradar -keyalg RSA -keysize 4096 -validity 10000
```

Pick a strong password and save the `.jks` file and password in your password manager. Never commit them.

Then add four repository secrets in GitHub (Settings > Secrets and variables > Actions > New repository secret):

| Secret | Value |
|---|---|
| `ANDROID_KEYSTORE_BASE64` | the file as base64: `base64 -w0 flowradar-upload.jks` (Windows PowerShell: `[Convert]::ToBase64String([IO.File]::ReadAllBytes("flowradar-upload.jks"))`) |
| `ANDROID_KEYSTORE_PASSWORD` | the keystore password |
| `ANDROID_KEY_ALIAS` | `flowradar` |
| `ANDROID_KEY_PASSWORD` | the key password (same as the keystore password unless you chose another) |

Run the "Android app" workflow again (Actions > Android app > Run workflow). The run's artifact then holds a signed
`FlowRadar.aab`.

Note: the APK on the website so far is a debug build. Phones that installed it must uninstall it once before
installing the signed version (Android refuses an update signed with a different key). Their plan comes back with
their license key or by signing in.

## Free route first: Indus Appstore — **You**

Indus Appstore (by PhonePe) charges no listing fee in the first year and no commission, and lets the app keep its
own payments (USDT), so nothing in the app has to change. Its developer portal is linked from indusappstore.com and
signs you in with your mobile number; it asks for Indian verification details (keep your PAN and, if you have
one, GST details ready). Upload the signed `FlowRadar.aab` (or `FlowRadar.apk`), the listing text and the images
from this folder, then submit for review.

## 2. Google Play — **You**

Official rules: Play Console sign-up (https://support.google.com/googleplay/android-developer/answer/6112435),
testing for new personal accounts (https://support.google.com/googleplay/android-developer/answer/14151465).

1. Create a developer account at play.google.com/console with your Google account: choose **Personal**,
   pay the **US$25** one-time fee, and verify your identity (government ID and a card in your legal name).
   Verify an Android phone with the Play Console app.
2. Create the app: name "FlowRadar", default language English, App, Free.
3. **Store listing**: paste `listing/en-US/title.txt`, `short_description.txt` and `full_description.txt`; upload
   `images/icon-512.png`, `images/feature-graphic-1024x500.png` and the phone screenshots. Category: Finance.
   Contact email: supportflowrader@gmail.com. Website: https://flowradar.dpdns.org
4. **App content** (left menu > Policy > App content), answers that match the app today:
   - Privacy policy: `https://flowradar.dpdns.org/privacy`
   - Ads: No ads.
   - App access: some features need a paid plan. Make a free license key for the reviewer in `#/admin` >
     Business > "Give a license" (Pro, 30 days) and give it with the steps "More > Plans & free trial >
     I have a license key > paste > Use key".
   - Target audience: 18 and over.
   - Content rating: fill in the questionnaire honestly (no violence, no gambling, no user-to-user chat).
   - Financial features: FlowRadar shows market data, signals and paper-money bots and lets people connect their
     own Binance key to place their own orders. It is not an exchange and does not hold anyone's money or coins.
     Pick the options that match that; if none fits, choose the closest and explain it in the notes.
   - Data safety (suggested, check each against the form):
     - Collected: **Email address** (account management, optional), **Purchase history** (which plan, optional),
       **Other IDs / device or other IDs** for sign-in records with IP address (security, fraud prevention),
       **Other financial info** for a connected Binance API key (app functionality, optional, encrypted).
     - Not shared with third parties for advertising; not sold.
     - Encrypted in transit: Yes. Users can ask for deletion: Yes, URL `https://flowradar.dpdns.org/delete-account`.
5. **Closed test first** (required for personal accounts made after 13 Nov 2023): Testing > Closed testing >
   create a track, upload `FlowRadar.aab`, add **at least 12 testers** (their Google account emails) and keep
   them opted in for **14 days in a row**. Production stays locked until then.
6. After 14 days: Dashboard > "Apply for production", answer the questions about the test, then create a
   production release with the newest AAB and send it for review.

### Things Google may flag

- **Payments (biggest risk).** Play's Payments policy says digital subscriptions sold inside an app must use
  Google Play's billing, and the app may not lead users to another way to pay
  (https://support.google.com/googleplay/android-developer/answer/10281818). The app opens the live site, whose
  pricing page takes USDT. In India Google also allows a second payment option next to Google Play billing
  ("user choice billing", https://support.google.com/googleplay/android-developer/answer/13821247), but that
  still requires Play billing too. Before submitting, decide one of:
  1. Hide buying inside the Play build (the app still accepts a license key bought on the website), or
  2. Add Google Play billing for Lite and Pro inside the app.
  This change is not in this pull request.
- **"Just a website" apps.** Google removes apps that are only a web view of a website
  (https://android-developers.googleblog.com/2020/10/developer-tips-and-guides-common-policy.html). FlowRadar
  has app-only parts (its own menu, back button, splash, alerts), but more native features lower the risk.
- **Crypto.** Google's licence rules for crypto apps cover exchanges and wallets
  (https://support.google.com/googleplay/android-developer/answer/16329703). FlowRadar is neither, but its
  real-money trade page (your own Binance key) will get a closer look.

## 3. Other stores

| Store | Open to new apps? | Cost | File | Notes |
|---|---|---|---|---|
| Indus Appstore (PhonePe, India) | Yes when it opened in Feb 2024 (not rechecked today) | Free first year, then a small yearly fee | not checked | No commission on in-app payments, any payment gateway allowed (PhonePe press release). Good fit for India and for USDT plans. |
| Samsung Galaxy Store | Yes | Not stated on Samsung's page | not stated | Needs "commercial seller" status: name must match ID and bank, takes several days (developer.samsung.com/galaxy-store/how-to-distribute.html). |
| Aptoide (Aptoide Connect) | Yes | Reviews need an active Aptoide Connect subscription | APK | Asks apps with in-app purchases to use Aptoide's billing SDK, and to prove ownership (docs.connect.aptoide.com/docs/app-submission-overview). Low priority. |
| APKPure, Uptodown | Not checked | — | APK | I found no official developer page for either; check their sites after Play is live. |
| Amazon Appstore | **No** | — | — | Closed for Android phones on 20 Aug 2025; no new phone apps since Feb 2025. |
| Huawei AppGallery | Not checked | — | — | Low priority for India. |

## 4. Developer verification for downloads outside Play

Google is rolling out "Android developer verification": apps installed on certified Android phones must come
from a registered developer, even when downloaded from a website or another store. It started on 30 Sep 2026 in
Indonesia, Singapore and Thailand and is planned for every country in 2027
(https://support.google.com/android-developer-console/answer/16561738). A Play Console account counts; register
the package name `org.dpdns.flowradar` and the signing key there so the website APK keeps installing.
