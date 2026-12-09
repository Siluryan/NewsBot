#!/usr/bin/env python3
"""Renova LINKEDIN_ACCESS_TOKEN via refresh_token e atualiza secrets no GitHub."""
import os
import sys
import requests


def update_github_secret(repo: str, secret_name: str, secret_value: str, pat: str) -> None:
    from nacl import encoding, public
    import base64

    headers = {
        "Authorization": f"Bearer {pat}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    base = f"https://api.github.com/repos/{repo}"

    r = requests.get(f"{base}/actions/secrets/public-key", headers=headers, timeout=15)
    r.raise_for_status()
    key_data = r.json()
    key_id = key_data["key_id"]
    pub_key = public.PublicKey(key_data["key"].encode(), encoding.Base64Encoder)
    encrypted = base64.b64encode(
        public.SealedBox(pub_key).encrypt(secret_value.encode())
    ).decode()

    r2 = requests.put(
        f"{base}/actions/secrets/{secret_name}",
        headers=headers,
        json={"encrypted_value": encrypted, "key_id": key_id},
        timeout=15,
    )
    if r2.status_code not in (201, 204):
        raise RuntimeError(f"Falha ao atualizar {secret_name}: {r2.status_code} {r2.text}")
    print(f"Secret '{secret_name}' atualizado no GitHub.")


def main() -> None:
    client_id = os.environ["LINKEDIN_CLIENT_ID"]
    client_secret = os.environ["LINKEDIN_CLIENT_SECRET"]
    refresh_token = os.environ["LINKEDIN_REFRESH_TOKEN"]
    pat = os.environ.get("GITHUB_PAT") or os.environ.get("GH_PAT") or ""
    repo = os.environ.get("GITHUB_REPOSITORY", "")

    resp = requests.post(
        "https://www.linkedin.com/oauth/v2/accessToken",
        data={
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": client_id,
            "client_secret": client_secret,
        },
        timeout=30,
    )
    if resp.status_code != 200:
        print(f"ERROR: refresh falhou ({resp.status_code}): {resp.text}", file=sys.stderr)
        sys.exit(1)

    data = resp.json()
    access_token = data.get("access_token", "")
    new_refresh = data.get("refresh_token") or refresh_token
    expires_in = data.get("expires_in")

    if not access_token:
        print(f"ERROR: resposta sem access_token: {data}", file=sys.stderr)
        sys.exit(1)

    days = int(expires_in / 86400) if expires_in else "?"
    print(f"Novo access_token obtido. Expira em ~{days} dias.")

    me = requests.get(
        "https://api.linkedin.com/v2/userinfo",
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=15,
    )
    if me.status_code != 200:
        print(f"ERROR: token novo rejeitado pelo /userinfo ({me.status_code})", file=sys.stderr)
        sys.exit(1)
    print(f"Token validado para sub={me.json().get('sub')}")

    gha_output = os.environ.get("GITHUB_OUTPUT", "")
    if gha_output:
        with open(gha_output, "a") as f:
            f.write("refreshed=true\n")
            f.write(f"days_left={days}\n")

    if pat and repo:
        update_github_secret(repo, "LINKEDIN_ACCESS_TOKEN", access_token, pat)
        if new_refresh != refresh_token:
            update_github_secret(repo, "LINKEDIN_REFRESH_TOKEN", new_refresh, pat)
            print("Refresh token rotacionado e salvo.")
        else:
            # Mantém o secret alinhado mesmo sem rotação (idempotente).
            update_github_secret(repo, "LINKEDIN_REFRESH_TOKEN", new_refresh, pat)
            print("Refresh token inalterado (secret confirmado).")
    else:
        print("GITHUB_PAT/GH_PAT ou GITHUB_REPOSITORY ausentes — secrets nao atualizados.")
        print("Defina-os no workflow para gravar LINKEDIN_ACCESS_TOKEN automaticamente.")



if __name__ == "__main__":
    try:
        main()
    except KeyError as e:
        print(f"ERROR: variavel de ambiente ausente: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
