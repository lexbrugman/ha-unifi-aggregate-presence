from datetime import timedelta

DOMAIN = "unifi_aggregate_presence"

CONF_SITE_ID = "site_id"
CONF_HOME_SUBNET = "home_subnet"
CONF_FIXED_HOSTS = "fixed_hosts"

DEFAULT_SITE_ID = "default"
DEFAULT_SCAN_INTERVAL = 60
DEFAULT_VERIFY_SSL = True
AWAY_GRACE_TIME = timedelta(minutes=5)
MIN_SCAN_INTERVAL = 10
MAX_SCAN_INTERVAL = 120  # leaves room for missed polls within the grace time
