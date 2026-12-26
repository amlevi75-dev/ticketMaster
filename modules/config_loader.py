"""
TicketMaster - Configuration Loader
Loads settings from config.yaml
"""
import yaml
import os
class Config:
    def __init__(self, config_file='config.yaml'):
        with open(config_file, 'r', encoding='utf-8') as f:
            self._config = yaml.safe_load(f)
    @property
    def postgres(self):
        return self._config.get('postgres', {})
    
    @property
    def database_path(self):
        """Get database path from config"""
        db_path = self._config.get('database', {}).get('path', 'ticketmaster.db')
        # If relative path, make it relative to project root
        if not os.path.isabs(db_path):
            # Get the directory where config_loader.py is located
            current_dir = os.path.dirname(os.path.abspath(__file__))
            # Go up one level to project root
            project_root = os.path.dirname(current_dir)
            # Join with the relative path
            db_path = os.path.join(project_root, db_path)
        
        return db_path
        
    @property
    def ad_enabled(self):
        """Check if Active Directory is enabled"""
        return self._config.get('active_directory', {}).get('enabled', False)
    
    @property
    def ad_config(self):
        """Get Active Directory configuration"""
        return self._config.get('active_directory', {})
    
    
    # Branding
    @property
    def app_name(self):
        return self._config['branding']['app_name']
    
    @property
    def company_name(self):
        return self._config['branding']['company_name']
        
    @property
    def version(self):
        return self._config['branding']['version']
    
    # Tickets
    @property
    def ticket_prefix(self):
        return self._config['tickets']['prefix']
    
    @property
    def ticket_priorities(self):
        return self._config['tickets']['priorities']
    
    @property
    def ticket_categories(self):
        return self._config['tickets']['categories']
    
    @property
    def network_problems(self):
        return self._config['network_problems']
    
    # Requests
    @property
    def request_prefix(self):
        return self._config['requests']['prefix']
    
    @property
    def request_types(self):
        return self._config['requests']['types']
    
    @property
    def hardware_required_fields(self):
        return self._config['requests'].get('hardware_required_fields', [])
    
    # Uploads
    @property
    def max_upload_mb(self):
        return self._config['uploads']['max_size_mb']
    
    @property
    def allowed_extensions(self):
        return set(self._config['uploads']['allowed_extensions'])
    
    @property
    def upload_path(self):
        path = self._config['uploads']['storage_path']
        # Support environment variable override
        return os.environ.get('UPLOAD_FOLDER', path)
    
    # Account types
    @property
    def account_types(self):
        return self._config.get('account_types', [])
    
    # Rooms
    @property
    def rooms(self):
        return self._config.get('rooms', [])
    
    # SLA
    @property
    def sla_defaults(self):
        return self._config['sla_defaults']
        
        
    # Teams
    @property
    def teams(self):
        return self._config.get('teams', [])
    @property
    def team_categories(self):
        return self._config.get('team_categories', {})
    @property
    def team_problem_types(self):
        return self._config.get('team_problem_types', {})
    # JWT
    @property
    def jwt_secret(self):
        return self._config.get('jwt', {}).get('secret')
    @property
    def jwt_expire_hours(self):
        return self._config.get('jwt', {}).get('expire_hours', 8)
    @property
    def departments(self):
        return self._config.get('departments', [])

    # Which teams collect an asset tag on new tickets
    @property
    def asset_teams(self):
        return self._config.get('asset_teams', ['it'])

    # Social Media category fields
    @property
    def social_media_platforms(self):
        return self._config.get('social_media_platforms', [])

    @property
    def social_media_sources(self):
        return self._config.get('social_media_sources', [])

    @property
    def social_media_accounts(self):
        return self._config.get('social_media_accounts', [])

    # Config-driven category question forms
    @property
    def category_forms(self):
        return self._config.get('category_forms', {})

    # SSO (ADFS via OIDC)
    @property
    def oidc(self):
        return self._config.get('oidc', {})

    # Inbound webhooks: systems allowed to open tickets
    @property
    def webhook_sources(self):
        return (self._config.get('webhooks') or {}).get('sources') or []

    # Outbound webhook: where staff can send a ticket to become a task.
    # Read it through outbound_webhook.settings(), since Admin can override it.
    @property
    def webhook_outbound(self):
        return (self._config.get('webhooks') or {}).get('outbound') or {}

    # Exchange / email
    @property
    def exchange(self):
        return self._config.get('exchange', {})

# Global config instance
config = Config()
