# HTTPS and Google sign-in on the LAN server

This is a one-time setup before turning on [accounts](dictionary-workflow.md#accounts-on-the-server-in-development).
The examples use `words.example.org`. The server stays unreachable from the internet.

## 1. Domain

1. In the AWS console open **Route 53** and register a domain. Amazon creates its hosted zone. Confirm the
   contact address when Amazon asks by email.
2. Open the hosted zone and note its ID, which starts with `Z`.
3. Create a record of type **A** for the name you will use. Its value is the local address of the server.
4. In the router, reserve that local address for the server so it never changes.

If the name does not open on some devices although the record is correct, the router may block public names
with local addresses. Look for an exception to its DNS rebind protection.

## 2. AWS key for certificates

The proxy proves ownership of the domain with a temporary DNS record. Give it a key that can change only that
record.
In **IAM** create a user without console access, attach this policy and create an access key. Replace both
`ZONEID` values and `words.example.org`.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "route53:ListResourceRecordSets",
      "Resource": "arn:aws:route53:::hostedzone/ZONEID"
    },
    {
      "Effect": "Allow",
      "Action": "route53:ChangeResourceRecordSets",
      "Resource": "arn:aws:route53:::hostedzone/ZONEID",
      "Condition": {
        "ForAllValues:StringEquals": {
          "route53:ChangeResourceRecordSetsRecordTypes": "TXT",
          "route53:ChangeResourceRecordSetsNormalizedRecordNames": "_acme-challenge.words.example.org"
        }
      }
    }
  ]
}
```

## 3. HTTPS proxy

The proxy in `proxy/` is a small Go program. It uses [CertMagic](https://github.com/caddyserver/certmagic) for
certificates from Let's Encrypt and runs as a separate service without administrator rights. It keeps the
AWS key away from the application.

On the publishing computer:

```sh
make send-proxy TARGET=user@server
```

On the server, the first run creates the settings file. Fill it in and run the script again:

```sh
sudo sh ~/deuxmots-proxy/setup.sh
sudo nano /etc/deuxmots-proxy/env
sudo sh ~/deuxmots-proxy/setup.sh
sudo journalctl -fu deuxmots-proxy
```

The settings start with the test service of Let's Encrypt. When the log says `certificate obtained
successfully`, delete the `DEUXMOTS_ACME_CA` line, run the script again and wait for the same message.
Certificates renew by themselves.

If a new version of the proxy does not start, `setup.sh` returns the previous one. It keeps your settings.

## 4. Google sign-in

Menu names can change. These follow Google's help pages for
[clients](https://support.google.com/cloud/answer/15549257), [branding](https://support.google.com/cloud/answer/15549049)
and [audience](https://support.google.com/cloud/answer/15549945), read on 2026-12-29.

1. Open [Google Auth Platform](https://console.developers.google.com/auth/clients) with your Google account.
   Create a project and register the application when asked.
2. **Branding.** Enter the application name and your email as support and developer contact. Leave the logo
   empty. Add your domain, such as `example.org`, under **Authorized domains**.
3. **Audience.** Choose **External**. The status can stay **Testing**. Google exempts applications that
   request only name, email and profile from the test user list and the seven-day limit.
4. **Clients.** Create a client of type **Web application**. Add this redirect address exactly, and no
   JavaScript origin: `https://words.example.org/auth/google/callback`
5. Save the client ID and secret at once. Google shows the secret only when the client is created.

Do not add other scopes. If Google asks for a payment card, stop. This sign-in should not need one.
Google deletes clients that nobody uses for six months, after a warning by email.

## 5. Application settings

On the server create the two files described under
[accounts](dictionary-workflow.md#accounts-on-the-server-in-development). `~/.config/deuxmots/env` contains:

```
DEUXMOTS_BASE_URL=https://words.example.org
DEUXMOTS_GOOGLE_CLIENT_ID=...
DEUXMOTS_GOOGLE_CLIENT_SECRET=...
```

Then deploy with `ACCOUNTS=on`. From that moment the old address with the port number stops working for
other devices, and everyone uses the HTTPS address. Invite people on the server.
Prefer Gmail addresses, because Google may not notice when another address gets a new owner:

```sh
~/deuxmots-api/deuxmots-server admin --db ~/.local/share/deuxmots/users.sqlite invite person@example.org
```
