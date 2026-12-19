"""
Active Directory Authentication Module

"""
import logging

from ldap3 import Server, Connection, ALL, NTLM, SUBTREE
from ldap3.core.exceptions import LDAPException
from modules.config_loader import config
from modules.log_setup import log_event

log = logging.getLogger(__name__)


class ADAuth:
    """Active Directory authentication handler"""
    
    def __init__(self):
        self.enabled = config.ad_enabled
        if self.enabled:
            self.ad_config = config.ad_config
            self.server = Server(
                self.ad_config.get('server'),
                port=self.ad_config.get('port', 389),
                use_ssl=self.ad_config.get('use_ssl', False),
                get_info=ALL
            )
    
    def authenticate(self, username, password):
        """
        Authenticate user against Active Directory
        
        Args:
            username: User's username (sAMAccountName)
            password: User's password
            
        Returns:
            dict: User info if successful, None if failed
            {
                'username': 'jdoe',
                'email': 'john.doe@company.local',
                'display_name': 'John Doe',
                'role': 'user',
                'team': 'it',
                'groups': ['CN=IT Staff,OU=Groups,...']
            }
        """
        if not self.enabled:
            return None
        
        try:
            from ldap3 import Server, Connection, ALL, SUBTREE, Tls
            import ssl
            
            ad_config = self.ad_config
            use_ssl = ad_config.get('use_ssl', False)
            tls = None
            if use_ssl:
                tls = Tls(
                    validate=ssl.CERT_NONE,
                    version=ssl.PROTOCOL_TLSv1_2
            )            
         
            server = Server(
                ad_config.get('server').replace('ldaps://', '').replace('ldap://', ''),                
                port=ad_config.get('port', 636 if use_ssl else 389),
                use_ssl=use_ssl,
                tls=tls,
                get_info=ALL
            )
            
            # Build user principal name (UPN)
            domain = self._get_domain()
            user_principal = f"{username}@{domain}"
            
            log_event(log, logging.INFO, "AD authentication attempt",
                       user=username, action="ad_login", use_ssl=use_ssl)
            
            # Bind the user credentials
            conn = Connection(
                server,
                user=user_principal,
                password=password,
                auto_bind=True,
                raise_exceptions=True
            )
            
            if not conn.bind():
                    print (f"AD bind failed for {username}")
                    return None
            print (f"AD bind successful for {username}")
            
            # Search for user details
            search_base = self.ad_config.get('user_search_base')
            username_attr = self.ad_config.get('username_attribute', 'sAMAccountName')
            search_filter = f"({username_attr}={username})"
            
            log_event(log, logging.DEBUG, "AD directory search",
                       user=username, action="ad_search", search_base=search_base)
            
            conn.search(
                search_base=search_base,
                search_filter=search_filter,
                search_scope=SUBTREE,
                attributes=[
                    username_attr,
                    self.ad_config.get('email_attribute', 'mail'),
                    self.ad_config.get('display_name_attribute', 'displayName'),
                    'memberOf'
                ]
            )
            
            if not conn.entries:
                log_event(log, logging.WARNING, "AD authentication failed: user not found",
                    user=username, action="ad_login", result="failure")
                return None
            
            # Get user entry
            entry = conn.entries[0]
            groups = [str(g) for g in entry.memberOf] if hasattr(entry, 'memberOf') else []

            # Extract user info
            user_info = {
                # Lowercase: AD's sAMAccountName is case-insensitive, so store
                # one canonical form or each casing becomes its own users row.
                'username': (username or "").strip().lower(),
                'email': str(entry[self.ad_config.get('email_attribute', 'mail')]),
                'display_name': str(entry[self.ad_config.get('display_name_attribute', 'displayName')]),
                'groups': groups,
                'role': self._get_role_from_groups(groups),
                'team': self._get_team_from_groups(groups),
            }
            
            conn.unbind()
            
            log_event(log, logging.INFO, "AD authentication succeeded",
                       user=username, action="ad_login", result="success")
            return user_info
            
        except LDAPException as e:
            log_event(log, logging.ERROR, "AD authentication error",
                       user=username, action="ad_login", result="error", error=str(e))
            return None
        except Exception as e:
            log_event(log, logging.ERROR, "AD authentication unexpected error",
                       user=username, action="ad_login", result="error", error=str(e))
            return None
    
    def _get_domain(self):
        """Extract domain from base DN"""
        base_dn = self.ad_config.get('base_dn', '')
        # Convert DC=company,DC=local to company.local
        parts = [part.split('=')[1] for part in base_dn.split(',') if part.startswith('DC=')]
        return '.'.join(parts)
    
    def _get_role_from_groups(self, groups):
        """Map AD groups to application roles"""
        role_mapping = self.ad_config.get('role_mapping', {})
        
        # Check each group mapping
        for group_dn, role in role_mapping.items():
            if group_dn == 'default':
                continue
            if group_dn in groups:
                return role
        
        # Return default role
        return role_mapping.get('default', 'user')

    def lookup_user(self, username: str) -> dict | None:
        """
        Look up a user in AD by username using a service account — no user
        password needed.

        Used by SSO: ADFS does not reliably emit a display-name claim (it
        depends entirely on how the issuance transform rules were written),
        and the directory is the authoritative source for it anyway — correct
        spelling, correct Hebrew, and it stays correct if someone's name
        changes without anyone touching ADFS.

        Deliberately independent of self.enabled / self.server: those only
        exist when direct LDAP password-bind login is turned on, but this
        lookup uses a service account and has nothing to do with that flag —
        an install can have password-bind login disabled and still want this.
        """
        ad_config = config.ad_config or {}
        bind_dn = ad_config.get("bind_dn")
        bind_password = ad_config.get("bind_password")
        if not bind_dn or not bind_password:
            return None

        try:
            server = Server(
                ad_config.get("server"),
                port=ad_config.get("port", 389),
                use_ssl=ad_config.get("use_ssl", False),
                get_info=ALL,
            )
            conn = Connection(
                server, user=bind_dn, password=bind_password,
                authentication="SIMPLE",
            )
            if not conn.bind():
                return None

            username_attr = ad_config.get("username_attribute", "sAMAccountName")
            email_attr = ad_config.get("email_attribute", "mail")
            display_attr = ad_config.get("display_name_attribute", "displayName")

            # memberOf is fetched here for the same reason display name is:
            # ADFS only includes group membership in the token if someone
            # explicitly added a group-claim issuance rule, and very often
            # nobody has. Without it, role_mapping/team_mapping have nothing
            # to match against and every SSO user silently gets the default
            # role — which is a much quieter failure than a login error, so
            # it's worth not depending on ADFS for this at all.
            conn.search(
                ad_config.get("user_search_base"),
                f"({username_attr}={username})",
                search_scope=SUBTREE,
                attributes=[username_attr, email_attr, display_attr, "memberOf"],
            )
            if not conn.entries:
                return None

            entry = conn.entries[0]

            def ad_str(val, fallback=""):
                s = str(val) if val else fallback
                if isinstance(s, bytes):
                    s = s.decode("utf-8", errors="replace")
                return s or fallback

            groups = [str(g) for g in entry.memberOf] if hasattr(entry, "memberOf") else []

            domain = self._get_domain()
            return {
                "username": ad_str(getattr(entry, username_attr, None), username),
                "display_name": ad_str(getattr(entry, display_attr, None), username),
                "email": ad_str(getattr(entry, email_attr, None), f"{username}@{domain}"),
                "groups": groups,
            }
        except Exception as e:
            log_event(log, logging.WARNING, "AD directory lookup failed",
                user=username, action="ad_lookup", result="error", error=str(e))
            return None

    def present_usernames(self, usernames):
        """
        Given a list of app usernames, return which ones currently exist in AD.

        Binds ONCE with the service account (bind_dn/bind_password) and searches
        in chunks using an OR filter, so it costs a handful of queries rather
        than one bind per user. Returns a dict:

            {"configured": bool,   # is a service account configured at all?
             "ok": bool,           # did the directory query actually run?
             "present": set(...),  # lowercased usernames found in AD
             "error": str | None}

        `ok` is the important one for callers: when it is False the result says
        nothing about whether a user exists (AD was unreachable / not set up),
        so callers must NOT treat absence as "missing from AD" in that case.
        """
        result = {"configured": False, "ok": False, "present": set(), "error": None}

        ad_config = config.ad_config or {}
        bind_dn = ad_config.get("bind_dn")
        bind_password = ad_config.get("bind_password")
        search_base = ad_config.get("user_search_base")
        if not bind_dn or not bind_password or not search_base:
            result["error"] = "No AD service account / search base configured"
            return result
        result["configured"] = True

        wanted = [u for u in (usernames or []) if u]
        if not wanted:
            result["ok"] = True
            return result

        try:
            from ldap3.utils.conv import escape_filter_chars
        except Exception:
            def escape_filter_chars(s):  # minimal fallback
                return (s or "").replace("\\", "\\5c").replace("*", "\\2a") \
                                .replace("(", "\\28").replace(")", "\\29").replace("\0", "\\00")

        username_attr = ad_config.get("username_attribute", "sAMAccountName")
        try:
            server = Server(
                ad_config.get("server"),
                port=ad_config.get("port", 389),
                use_ssl=ad_config.get("use_ssl", False),
                get_info=ALL,
            )
            conn = Connection(
                server, user=bind_dn, password=bind_password,
                authentication="SIMPLE",
            )
            if not conn.bind():
                result["error"] = "AD bind failed (check service account credentials)"
                return result

            found = set()
            # Chunk the OR filter so it stays well under AD's filter-size limits.
            for i in range(0, len(wanted), 100):
                chunk = wanted[i:i + 100]
                clauses = "".join(f"({username_attr}={escape_filter_chars(u)})" for u in chunk)
                conn.search(
                    search_base,
                    f"(|{clauses})",
                    search_scope=SUBTREE,
                    attributes=[username_attr],
                )
                for entry in conn.entries:
                    val = getattr(entry, username_attr, None)
                    if val:
                        found.add(str(val).strip().lower())
            conn.unbind()

            result["present"] = found
            result["ok"] = True
            return result
        except Exception as e:
            log_event(log, logging.WARNING, "AD directory sync lookup failed",
                action="ad_sync", result="error", error=str(e))
            result["error"] = str(e)
            return result

    def _get_team_from_groups(self, groups):
        """
        Map AD groups to a team id — same shape as role_mapping, read from a
        separate `team_mapping` block so one group can drive both at once
        (e.g. the Tech-Staff group grants the staff role AND puts them on
        the tech team).

        No `team_mapping` configured means everyone lands on the default
        team, same as before teams existed.
        """
        team_mapping = self.ad_config.get('team_mapping', {})

        for group_dn, team in team_mapping.items():
            if group_dn == 'default':
                continue
            if group_dn in groups:
                return team

        return team_mapping.get('default', 'it')
    
    def sync_user_to_db(self, user_info):
        """
        Sync AD user to local database
        
        Args:
            user_info: Dict with username, email, display_name, role, team
            
        Returns:
            int: User ID in database
        """
        from modules.database import get_db

        team = user_info.get('team', 'it')

        # Normalise here too — this path does its own raw SQL rather than going
        # through UserDB, so UserDB's lowercasing never runs on it. Match on
        # lower() so an existing mixed-case row is found instead of duplicated.
        uname = (user_info.get('username') or "").strip().lower()
        user_info['username'] = uname

        with get_db() as conn:
            # Check if user exists
            existing = conn.execute(
                "SELECT id, role FROM users WHERE lower(username) = %s",
                (uname,)
            ).fetchone()

            # License gate: an AD group may grant a staff/admin role, but each
            # such active user consumes a licensed seat. If the pool is full
            # and this user isn't already in it, log them in as a plain 'user'
            # rather than breaking their login or silently exceeding the
            # license. (They're promoted automatically once a seat frees up.)
            from modules import license as licensing
            priv = licensing.PRIVILEGED_ROLES
            already_priv = bool(existing and existing.get("role") in priv)
            if user_info.get('role') in priv and not already_priv:
                lic = licensing.current()
                used_row = conn.execute(
                    "SELECT COUNT(*) n FROM users WHERE role IN ('it_staff','system_admin') "
                    "AND is_active = 1 AND lower(username) <> %s",
                    (uname,)
                ).fetchone()
                used = (used_row or {}).get("n", 0) or 0
                if used >= lic.max_staff_seats:
                    log_event(log, logging.WARNING,
                        "License seat limit reached — signing AD user in as regular user",
                        user=uname, action="license_cap",
                        used=used, limit=lic.max_staff_seats)
                    user_info['role'] = 'user'

            if existing:
                # Update existing user. Role and team are re-derived from AD
                # groups on every login — same as before for role, and now
                # team follows the same rule: whichever group membership
                # says today wins, so a user moved between AD groups lands
                # on the right team at their next sign-in without anyone
                # touching Admin. It also means a team set by hand in Admin
                # for an AD account will be overwritten at the next login;
                # manage AD users' teams through AD groups, the same caveat
                # that already applies to their role.
                conn.execute("""
                    UPDATE users 
                    SET email = %s,
                        display_name = %s,
                        role = %s,
                        team = %s,
                        last_sync = NOW(),
                        is_active = 1
                    WHERE username = %s
                """, (
                    user_info['email'],
                    user_info['display_name'],
                    user_info['role'],
                    team,
                    user_info['username']
                ))
                # Positional indexing — existing[0] — is SQLite-Row-only.
                # psycopg2's RealDictCursor rows have no positional access
                # at all; named access is required, and works under both.
                user_id = existing["id"]
            else:
                # Create new user. cursor.lastrowid is SQLite-only —
                # RETURNING id is the real thing under Postgres.
                cursor = conn.execute("""
                    INSERT INTO users (username, email, display_name, role, team, is_active, last_sync)
                    VALUES (%s, %s, %s, %s, %s, 1, NOW())
                    RETURNING id
                """, (
                    user_info['username'],
                    user_info['email'],
                    user_info['display_name'],
                    user_info['role'],
                    team,
                ))
                from modules.pg_db import returning_id
                user_id = returning_id(cursor)
            
            return user_id


# Global instance
ad_auth = ADAuth()
