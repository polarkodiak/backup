#!/bin/sh
# Authenticate this file independently BEFORE running it. See README.md.
set -eu
umask 077
unset CDPATH ENV BASH_ENV PERL5OPT PERL5LIB PERLLIB OPENSSL_MODULES OPENSSL_ENGINES
export PATH=/usr/bin:/bin:/usr/sbin:/sbin OPENSSL_CONF=/dev/null
cd "$(dirname "$0")"
case "$(uname -s)" in
    Darwin) openssl=/opt/homebrew/opt/openssl@3/bin/openssl ;;
    Linux) openssl=/usr/bin/openssl ;;
    *) echo "Unsupported verifier platform." >&2; exit 1 ;;
esac
[ -x "$openssl" ] || { echo "STOP. Trusted OpenSSL 3.5 or later required." >&2; exit 1; }
ml=d99e39e9db2c38c9b6db006260926084b7d0e1123a28adba5b8ddaacc5e64794f392a3e7a07a291e3fda744205e4bcda8e063d7e34bd7d9f94d781a1c5114725
slh=f99b1b2f5ee9e486a5978b8f740c9bc0148462e8f1460149a0a4ee021ab86a129ec19f7cf8eb101928267e0e111295b07956dbccdd0ffcfb4c9666a61027abb7
for file in ml-dsa-87.pem slh-dsa-sha2-256s.pem SHA512SUMS SHA512SUMS.ml SHA512SUMS.slh README.md RECOVERY.md SECURITY.md backup.py emergency.py install.sh verify.sh; do
    [ -f "$file" ] && [ ! -L "$file" ] || { echo "STOP. Missing or unsafe $file" >&2; exit 1; }
done
printf '%s  ml-dsa-87.pem\n%s  slh-dsa-sha2-256s.pem\n' "$ml" "$slh" | shasum -a 512 -c
"$openssl" pkeyutl -verify -pubin -inkey ml-dsa-87.pem -rawin -in SHA512SUMS -sigfile SHA512SUMS.ml
"$openssl" pkeyutl -verify -pubin -inkey slh-dsa-sha2-256s.pem -rawin -in SHA512SUMS -sigfile SHA512SUMS.slh
shasum -a 512 -c SHA512SUMS
echo "VERIFIED. Both signatures and all listed files passed."
