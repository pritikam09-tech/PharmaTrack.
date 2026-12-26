"""Basic prototype authentication using salted PBKDF2 hashes in Streamlit secrets."""
import hashlib
import hmac
import secrets
import time
from getpass import getpass
from pathlib import Path
import json

ITERATIONS = 600_000


def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, ITERATIONS)
    return f'{salt.hex()}:{digest.hex()}'


def verify_password(password, stored):
    try:
        salt_hex, digest_hex = stored.split(':')
        salt, expected = bytes.fromhex(salt_hex), bytes.fromhex(digest_hex)
        if len(salt) != 16 or len(expected) != 32:
            return False
        actual = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, ITERATIONS)
        return hmac.compare_digest(actual, expected)
    except (ValueError, AttributeError, TypeError):
        return False


def require_login(st):
    """Stop the app before any inventory page is rendered unless authenticated."""
    try:
        users = st.secrets['pharmatrack_users']
        if not users:
            raise KeyError('No accounts')
    except (KeyError, FileNotFoundError):
        st.title('💊 PharmaTrack')
        st.error('Login is not configured. Ask the project administrator to set up access.')
        st.stop()

    username = st.session_state.get('authenticated_user')
    if username and username in users:
        st.sidebar.caption(f'Signed in as {username}')
        if st.sidebar.button('Logout', key='pharmatrack_logout'):
            st.session_state.clear()
            st.rerun()
        return

    st.session_state.pop('authenticated_user', None)
    st.title('💊 PharmaTrack')
    st.caption('Pharmacy Inventory Management')
    st.subheader('Login')
    with st.form('pharmatrack_login', clear_on_submit=True):
        username = st.text_input('Username')
        password = st.text_input('Password', type='password')
        submitted = st.form_submit_button('Login', use_container_width=True)
    if submitted:
        # Modest session-level delay; not a distributed rate limiter.
        if time.monotonic() < st.session_state.get('login_retry_after', 0):
            st.error('Please wait a few seconds before trying again.')
        else:
            username = username.strip()
            stored = users.get(username, '00' * 16 + ':' + '00' * 32)
            valid = verify_password(password, stored)
            if valid and username in users:
                st.session_state.clear()
                st.session_state['authenticated_user'] = username
                st.rerun()
            else:
                st.session_state['login_retry_after'] = time.monotonic() + 3
                st.error('Incorrect username or password.')
    st.stop()


def setup():
    """Create a local secrets file interactively; never overwrite existing secrets."""
    path = Path(__file__).resolve().parent / '.streamlit' / 'secrets.toml'
    if path.exists():
        raise SystemExit('Secrets file already exists. Edit it privately or back it up before creating a new one.')
    accounts = {}
    print('Create login accounts for PharmaTrack. Leave username blank when finished.')
    while True:
        username = input('Username: ').strip()
        if not username:
            if accounts:
                break
            print('At least one account is required.')
            continue
        if username in accounts or not username.isascii() or not all(c.isalnum() or c in '._-' for c in username):
            print('Use a unique username containing letters, numbers, dots, underscores or hyphens.')
            continue
        password = getpass('Password (at least 12 characters): ')
        if len(password) < 12 or password != getpass('Confirm password: '):
            print('Password too short or confirmation does not match.')
            continue
        accounts[username] = hash_password(password)
        print('Account added.')
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8') as f:
        f.write('[pharmatrack_users]\n')
        for username, stored in accounts.items():
            f.write(f'{json.dumps(username)} = {json.dumps(stored)}\n')
    print('Local login configuration created. Keep .streamlit/secrets.toml private.')


if __name__ == '__main__':
    setup()
