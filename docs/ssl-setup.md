# SSL Setup for lab-snapshot

## Background

lab-snapshot communicates with vCenter over TLS. A vCenter often uses a certificate from its
own CA, which your system does not trust. You must configure one of two SSL options in your
environment or `.env`:

- **Option A (recommended):** CA bundle path via `LABSNAP_SSL_CA_BUNDLE`
- **Option B:** certificate thumbprint via `LABSNAP_SSL_THUMBPRINT`

Exactly one must be set. Setting both or neither raises a `ValidationError` at startup.

## Option A: CA Bundle (recommended)

1. Download the vCenter CA bundle:
   ```
   curl -k https://<vcenter>/certs/download.zip -o certs.zip
   ```
   Or open `https://<vcenter>/certs/download.zip` in a browser and save.

2. Extract the archive. The PEM files live under `certs/lin/`.

3. Concatenate into a single bundle:
   ```
   cat certs/lin/*.0 > vcenter-ca.pem
   ```

4. Store the `.pem` file outside the project repository (e.g., `~/.certs/vcenter-ca.pem`).
   The `.gitignore` blocks `*.pem` -- do NOT commit the CA bundle.

5. Set `LABSNAP_SSL_CA_BUNDLE` in your environment or `.env`:
   ```
   LABSNAP_SSL_CA_BUNDLE=/home/user/.certs/vcenter-ca.pem
   ```

## Option B: SHA-1 Thumbprint

1. Get the vCenter TLS certificate fingerprint:
   ```
   openssl s_client -connect <vcenter>:443 < /dev/null 2>/dev/null \
     | openssl x509 -noout -fingerprint -sha1
   ```

2. Set `LABSNAP_SSL_THUMBPRINT` in your `.env`:
   ```
   LABSNAP_SSL_THUMBPRINT=AA:BB:CC:DD:...
   ```

The tool reads the server's certificate, compares it with this value, and then accepts only that
certificate. The host name is not checked in this mode. SHA-256 and SHA-512 fingerprints work too.

**Warning:** The thumbprint changes when the vCenter TLS certificate is renewed.
After renewal you must update `LABSNAP_SSL_THUMBPRINT` -- the tool will refuse to
connect on mismatch (fails closed). CA bundle (Option A) does not have this problem.

## Security Note

`SmartConnectNoSSL` and `ssl._create_unverified_context()` are prohibited in
`lab-snapshot`. Neither option ever accepts an unverified certificate.
