#!/usr/bin/python3
"""Set Roundup admin password and email

Option:
    --pass=     unless provided, will ask interactively
    --email=    unless provided, will ask interactively
    --domain=   hostname or IP address used to open the tracker
"""

import sys
import getopt
import os
from libinithooks import inithooks_cache

from libinithooks.dialog_wrapper import Dialog
import ipaddress
import re
import subprocess
from urllib.parse import urlsplit

def usage(s=None):
    if s:
        print("Error:", s, file=sys.stderr)
    print("Syntax: %s [options]" % sys.argv[0], file=sys.stderr)
    print(__doc__, file=sys.stderr)
    sys.exit(1)

def tracker_domain(value):
    """Validate the public tracker address before changing its configuration."""
    value = value.strip()
    error = "Enter the hostname or IP address used to open Roundup."
    if value.upper() == "DEFAULT":
        return None, error
    try:
        address = urlsplit(value if "://" in value else "//" + value)
        host = address.hostname
        port = address.port
    except ValueError:
        return None, error
    if (not host or port == 0 or address.scheme not in ("", "https") or address.username
            or address.password or address.path not in ("", "/")
            or address.query or address.fragment):
        return None, error
    host = host.lower().rstrip(".")
    if host in ("example.com", "www.example.com"):
        return None, "Enter your server's hostname or IP address, not example.com."
    try:
        ip = ipaddress.ip_address(host)
        host = f"[{ip}]" if ip.version == 6 else str(ip)
    except ValueError:
        labels = host.split(".")
        if (len(host) > 253 or not all(
                re.fullmatch(r"(?!-)[a-z0-9-]{1,63}(?<!-)", label)
                for label in labels)):
            return None, error
    return host + (f":{port}" if port and port != 443 else ""), None

def main():
    try:
        opts, args = getopt.gnu_getopt(sys.argv[1:], "h",
                                       ['help', 'pass=', 'email=', 'domain='])
    except getopt.GetoptError as e:
        usage(e)

    password = ""
    email = ""
    domain = ""
    for opt, val in opts:
        if opt in ('-h', '--help'):
            usage()
        elif opt == '--pass':
            password = val
        elif opt == '--email':
            email = val
        elif opt == '--domain':
            domain = val

    if not password:
        d = Dialog('TurnKey Linux - First boot configuration')
        password = d.get_password(
            "Roundup Password",
            "Enter new password for the Roundup 'admin' account.")

    if not email:
        if 'd' not in locals():
            d = Dialog('TurnKey Linux - First boot configuration')

        email = d.get_email(
            "Roundup Email",
            "Enter email address for the Roundup 'admin' account.",
            "admin@example.com")

    # A persistent DEFAULT preseed needs an address during interactive retry.
    # Unattended setup must never wait for a terminal that may not exist.
    if (domain.upper() == "DEFAULT" and os.environ.get("_TURNKEY_INIT")
            and sys.stdin.isatty()):
        domain = ""

    if not domain:
        if 'd' not in locals():
            d = Dialog('TurnKey Linux - First boot configuration')
        current = inithooks_cache.read('APP_DOMAIN') or ""
        current, _ = tracker_domain(current)
        while True:
            entered = d.get_input(
                "Roundup address",
                "Enter the hostname or IP address people will use to open "
                "Roundup. The tracker and its links will use this address. "
                "You can change it later in Advanced Menu > Reconfigure.",
                current or "")
            domain, message = tracker_domain(entered)
            if not message:
                break
            d.error(message)
    else:
        domain, message = tracker_domain(domain)
        if message:
            print("Invalid Roundup address: " + message, file=sys.stderr)
            sys.exit(1)

    inithooks_cache.write('APP_EMAIL', email)
    inithooks_cache.write('APP_DOMAIN', domain)

    subprocess.run([
        "/home/roundup/venv/bin/roundup-admin",
        "-i", "/var/lib/roundup/tracker",
        "-u", "admin:turnkey",
        "set", "user1",
        "password=%s" % password,
        "address=%s" % email,
    ], check=True)

    conf = "/etc/roundup/tracker-config.ini"
    subprocess.run(["sed", "-i", "s|^web =.*|web = https://%s/|" % domain, conf], check=True)

    apache_conf = "/etc/apache2/sites-available/roundup.conf"
    subprocess.run(["sed", "-i", r"\|RewriteRule|s|https://.*|https://%s/\$1 [L,R=301]|" % domain, apache_conf], check=True)
    escaped_domain = re.escape(domain).replace("\\", "\\\\")
    subprocess.run(["sed", "-i", r"\|RewriteCond|s|!^.*|!^%s$|" % escaped_domain, apache_conf], check=True)

    subprocess.run(['service', 'apache2', 'restart'], check=True)
    

if __name__ == "__main__":
    main()
