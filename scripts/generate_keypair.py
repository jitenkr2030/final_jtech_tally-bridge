"""
JTech Tally Bridge - RSA keypair generator

One-time tool. Run this once to create your production keypair.

Usage:
    python scripts/generate_keypair.py

Outputs:
    keys/private_key.pem   (KEEP SECRET - never commit to repo)
    keys/public_key.pem    (safe to commit, embedded in app)

For testing, a separate keypair is auto-generated at:
    tests/fixtures/test_private_key.pem
    tests/fixtures/test_public_key.pem
"""

import os
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives import hashes


BASE = Path(__file__).resolve().parent.parent
KEYS_DIR = BASE / "keys"
TEST_KEYS_DIR = BASE / "tests" / "fixtures"


def generate_keypair(private_path: Path, public_path: Path):
    """Generate an RSA-2048 keypair and write to disk."""

    private_path.parent.mkdir(parents=True, exist_ok=True)

    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )

    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )

    public_key = private_key.public_key()
    public_pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )

    private_path.write_bytes(private_pem)
    public_path.write_bytes(public_pem)

    # Restrict private key file permissions
    if os.name == "posix":
        os.chmod(private_path, 0o600)

    print(f"Private key written: {private_path}")
    print(f"Public key written:  {public_path}")
    print()
    print("IMPORTANT:")
    print(f"  - Keep {private_path} SECRET. Never commit to git.")
    print(f"  - {public_path} is safe to commit (embedded in app).")
    print()


def main():
    print("=" * 60)
    print("JTech Tally Bridge - RSA KeyPair Generator")
    print("=" * 60)
    print()

    # Production keypair
    if (KEYS_DIR / "private_key.pem").exists():
        print(f"Production keypair already exists at {KEYS_DIR}/")
        print("Skipping production keypair generation.")
        print("To regenerate, delete keys/private_key.pem first.")
    else:
        print("Generating PRODUCTION keypair...")
        generate_keypair(KEYS_DIR / "private_key.pem", KEYS_DIR / "public_key.pem")

    # Test keypair (always regenerated)
    print("Generating TEST keypair (safe to commit)...")
    generate_keypair(
        TEST_KEYS_DIR / "test_private_key.pem",
        TEST_KEYS_DIR / "test_public_key.pem",
    )

    print("Done.")
    print()
    print("Next steps:")
    print("  1. Verify keys/private_key.pem is in .gitignore")
    print("  2. Verify tests/fixtures/test_*.pem are NOT in .gitignore")
    print("  3. Use scripts/issue_license.py to issue licenses for customers")


if __name__ == "__main__":
    main()
