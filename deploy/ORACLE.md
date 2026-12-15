# Run FlowRadar 24/7 for free on Oracle Cloud

Oracle's "Always Free" tier gives you a small server that never expires. FlowRadar runs there day and night,
and you open it from your phone or PC with a normal `https://` link and your password.

Time needed: about 30-45 minutes the first time.

## 1. Create the Oracle account

1. Go to **oracle.com/cloud/free** and click **Start for free**.
2. Sign-up needs a phone number and a **credit card** (only for identity checks; the Always Free server is not charged).
   Prepaid, virtual and PIN-only debit cards are usually refused.
3. **Home region: choose India South (Hyderabad), India West (Mumbai) or Singapore.**
   Do **not** choose a US region - Binance blocks US servers. The home region can't be changed later.

## 2. Create the server

1. In the Oracle console: **☰ → Compute → Instances → Create instance**.
2. **Image:** click *Edit* → *Change image* → **Canonical Ubuntu 24.04**.
3. **Shape:** *Change shape* → **Ampere** → **VM.Standard.A1.Flex** → **2 OCPUs, 12 GB memory**
   (Always Free allows up to 4 OCPUs / 24 GB in total).
4. **SSH keys:** choose *Generate a key pair for me* → click **Save private key** (keep this file safe!).
5. Click **Create**. Wait until it says **Running** and copy the **Public IP address**.

> "Out of capacity" error? Free ARM servers are popular. Try another *Availability domain* in the same screen,
> or try again a few hours later.

## 3. Open the web ports in Oracle's firewall

1. On the instance page, click the **Subnet** link → **Security Lists** → **Default Security List**.
2. **Add Ingress Rules**: Source CIDR `0.0.0.0/0`, IP Protocol **TCP**, Destination Port Range `80,443` → **Add**.

(The setup script opens the same ports inside the server itself.)

## 4. Connect to the server from Windows

Open **PowerShell** and run (change the key file path and IP):

```powershell
ssh -i "$HOME\Downloads\ssh-key-2026-12-15.key" ubuntu@YOUR.SERVER.IP
```

Type `yes` the first time. If it complains that the key file permissions are "too open", run this once and try again:

```powershell
icacls "$HOME\Downloads\ssh-key-2026-12-15.key" /inheritance:r /grant:r "$($env:USERNAME):R"
```

## 5. Install FlowRadar (one command)

In the server terminal (after `ssh`), paste:

```bash
curl -fsSL https://raw.githubusercontent.com/Partha8724/flowradar/main/deploy/oracle-setup.sh | bash
```

The first build takes about 5-10 minutes. At the end it prints:

- your web address, like `https://140-238-12-34.sslip.io` (free HTTPS through sslip.io - no domain needed)
- your **login password**
- the two lines to put in `mt5_bridge\.env` on your Windows PC (for forex/gold from MT5)

Open the address on your phone or PC, log in, and add it to your home screen (Chrome menu → *Add to Home screen*).

## 6. Turn on Binance trading (test money first)

```bash
bash ~/flowradar/deploy/set-binance-keys.sh
```

- Start with **test** mode: go to **demo.binance.com**, log in with your normal Binance account, click the profile icon →
  **Demo Trading API** → create a key. This one test key works for both spot and futures (fake money).
- When you switch to **live**, create a real Binance API key with **Enable Spot & Margin Trading**
  (and **Enable Futures** if you want futures), **never enable withdrawals**, and choose **Restrict access to trusted IPs**
  with your server's IP.
- The server refuses any order above `MAX_ORDER_USD` (default $100), more than `MAX_ORDERS_PER_DAY` orders,
  and leverage above `MAX_LEVERAGE`. Every order is logged in `~/flowradar/data/trades.jsonl`.

## Everyday commands (on the server)

| What | Command |
|---|---|
| Update to the newest FlowRadar | run the setup command from step 5 again |
| See live logs | `cd ~/flowradar && sudo docker compose logs -f flowradar` |
| Restart | `cd ~/flowradar && sudo docker compose restart` |
| Change settings | `nano ~/flowradar/.env` then `cd ~/flowradar && sudo docker compose up -d --force-recreate` |
| Show your password | `grep APP_PASSWORD ~/flowradar/.env` |

## Using your own domain instead of sslip.io (optional)

Point the domain's **A record** to the server IP, then set `SITE_ADDRESS=yourdomain.com` in `~/flowradar/.env`
and run `cd ~/flowradar && sudo docker compose up -d --force-recreate`. The HTTPS certificate is created automatically.
