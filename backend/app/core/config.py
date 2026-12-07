"""
Application configuration foundation.

Centralizes environment-based settings so the rest of the app never
reads os.environ directly. Real secrets live only in backend/.env
(git-ignored); backend/.env.example documents the expected keys with
placeholder values.
"""

import os
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from dotenv import load_dotenv

load_dotenv()

# Neon (and most managed Postgres providers) hand out a connection
# string with the plain "postgresql://" scheme and libpq-style query
# params such as sslmode/channel_binding. Those params are not
# understood by asyncpg, so this is the single place that translates
# a Neon connection string into something SQLAlchemy's async
# (asyncpg) driver accepts. Nothing else in the app should touch the
# raw DATABASE_URL string.
_ASYNC_DRIVER_SCHEME = "postgresql+asyncpg"
_LIBPQ_ONLY_QUERY_PARAMS = {"sslmode", "channel_binding"}


def _to_async_sqlalchemy_url(raw_url: str) -> str:
    parts = urlsplit(raw_url)
    query_pairs = [
        (key, value)
        for key, value in parse_qsl(parts.query)
        if key not in _LIBPQ_ONLY_QUERY_PARAMS
    ]
    return urlunsplit(
        (_ASYNC_DRIVER_SCHEME, parts.netloc, parts.path, urlencode(query_pairs), parts.fragment)
    )


class Settings:
    app_name: str = "Smart Lost-Person Assistance System API"
    _environment: str | None = None

    @property
    def environment(self) -> str:
        if self._environment is not None:
            return self._environment
        return os.getenv("ENVIRONMENT", "production")

    @environment.setter
    def environment(self, value: str):
        self._environment = value

    # asyncpg requires SSL to be negotiated via connect_args rather
    # than a "sslmode" URL query param. Neon always requires SSL, so
    # this is unconditional rather than an environment toggle.
    #
    # statement_cache_size=0 disables asyncpg's client-side prepared
    # statement cache. Neon's pooled connection endpoint (hostname
    # contains "-pooler") runs PgBouncer in transaction mode, which
    # does not support server-side prepared statements reliably
    # across pooled connections; leaving the cache on intermittently
    # raises "prepared statement does not exist" errors.
    database_connect_args: dict = {"ssl": True, "statement_cache_size": 0}

    # JWT signing algorithm. Centralized here so token creation
    # (security.py) and verification always agree — neither hard-codes
    # its own copy of the algorithm name.
    jwt_algorithm: str = os.getenv("JWT_ALGORITHM", "HS256")
    jwt_access_token_expire_minutes: int = int(
        os.getenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "30")
    )

    # How far into the future a submitted GPS location timestamp may
    # be before it's rejected as invalid. Not zero-tolerance, because
    # some clock drift between a patient's device and the server is
    # normal and expected; configurable (rather than a silent
    # hard-coded value) so this can be tuned without a code change.
    location_max_future_skew_seconds: int = int(
        os.getenv("LOCATION_MAX_FUTURE_SKEW_SECONDS", "300")
    )

    # How old a patient's newest stored location may be before the
    # caregiver-facing tracking status reports STALE instead of
    # ACTIVE. This is a technical freshness threshold only — it does
    # not represent a medical or risk judgment (see
    # docs/real-time-tracking.md). Configurable rather than
    # hard-coded so it can be tuned without a code change; 120s (2
    # minutes) is a reasonable development default given
    # watchPosition() update cadence varies with device/movement.
    location_stale_after_seconds: int = int(
        os.getenv("LOCATION_STALE_AFTER_SECONDS", "120")
    )

    # Safe-zone radius bounds, in meters. Configurable rather than
    # hard-coded so they can be tuned without a code change. 10m is a
    # sensible floor (a zone smaller than typical consumer GPS
    # accuracy would be unreliable to evaluate); 50000m (50km) is a
    # sensible ceiling — large enough to cover a whole town/city, but
    # deliberately well short of "an entire region/country", which
    # would defeat the purpose of a *safe* zone.
    safe_zone_min_radius_meters: float = float(
        os.getenv("SAFE_ZONE_MIN_RADIUS_METERS", "10")
    )
    safe_zone_max_radius_meters: float = float(
        os.getenv("SAFE_ZONE_MAX_RADIUS_METERS", "50000")
    )

    # Location history pagination bounds. Configurable rather than
    # hard-coded so they can be tuned without a code change. 100 is a
    # reasonable default page (enough recent context without loading
    # an unbounded history); 500 is a ceiling that keeps a single
    # request's payload and query cost bounded regardless of how many
    # GPS observations a patient has accumulated over time.
    location_history_default_limit: int = int(
        os.getenv("LOCATION_HISTORY_DEFAULT_LIMIT", "100")
    )
    location_history_max_limit: int = int(
        os.getenv("LOCATION_HISTORY_MAX_LIMIT", "500")
    )

    # --- ML / risk detection ---
    # How many stored locations a patient needs before K-Means/
    # Isolation Forest will run at all. Below this, both algorithms
    # would be fitting a model on too little data to mean anything —
    # the ML layer reports INSUFFICIENT_DATA instead of a fabricated
    # result. 10 is a low but meaningful floor for an academic dataset;
    # configurable rather than hard-coded so it can be tuned without a
    # code change.
    ml_min_locations_required: int = int(os.getenv("ML_MIN_LOCATIONS_REQUIRED", "10"))

    # Only locations within this many days are fed to the ML models —
    # bounds both the query and the training set size regardless of
    # how long a patient has been tracked; old, no-longer-representative
    # movement doesn't dilute "the patient's current normal pattern."
    ml_history_window_days: int = int(os.getenv("ML_HISTORY_WINDOW_DAYS", "30"))

    # Hard cap on how many locations within that window are ever
    # loaded into memory/fed to the models — bounds query cost and
    # training time regardless of how frequently a patient's device
    # reports. When exceeded, the MOST RECENT samples are kept (recent
    # behavior matters more than older behavior for "what is normal
    # for this patient right now").
    ml_max_training_samples: int = int(os.getenv("ML_MAX_TRAINING_SAMPLES", "2000"))

    # K-Means: fixed cluster count and a fixed random_state (rather
    # than sklearn's default of unseeded randomness) so the same input
    # data always produces the same clusters/labels — a prerequisite
    # for this being testable and explainable, not a black box that
    # answers differently each run.
    ml_kmeans_clusters: int = int(os.getenv("ML_KMEANS_CLUSTERS", "3"))
    ml_kmeans_random_state: int = int(os.getenv("ML_KMEANS_RANDOM_STATE", "42"))

    # Isolation Forest: `contamination` is sklearn's expected proportion
    # of outliers in the training data; 0.1 (10%) is a conventional
    # default. Deterministic random_state for the same reason as above.
    ml_isolation_forest_contamination: float = float(
        os.getenv("ML_ISOLATION_FOREST_CONTAMINATION", "0.1")
    )
    ml_isolation_forest_random_state: int = int(
        os.getenv("ML_ISOLATION_FOREST_RANDOM_STATE", "42")
    )

    # A patient's latest location is flagged "far from any known
    # movement cluster" when its distance to its own K-Means cluster
    # centroid exceeds this many meters. This is a separate, additional
    # risk signal from Isolation Forest's own anomaly flag — see
    # docs/ml-risk-detection.md for why both exist.
    ml_far_from_cluster_meters: float = float(
        os.getenv("ML_FAR_FROM_CLUSTER_METERS", "2000")
    )

    # --- Risk detection scoring ---
    # A simple, documented, deterministic point system: each active
    # risk signal contributes its configured weight; the total is
    # compared against the two thresholds below to produce a technical
    # NORMAL/WARNING/HIGH level. None of this is a medical judgment —
    # see docs/ml-risk-detection.md.
    risk_weight_outside_safe_zone: int = int(os.getenv("RISK_WEIGHT_OUTSIDE_SAFE_ZONE", "2"))
    risk_weight_anomalous_movement: int = int(os.getenv("RISK_WEIGHT_ANOMALOUS_MOVEMENT", "2"))
    risk_weight_stale_location: int = int(os.getenv("RISK_WEIGHT_STALE_LOCATION", "1"))
    risk_weight_far_from_cluster: int = int(os.getenv("RISK_WEIGHT_FAR_FROM_CLUSTER", "1"))
    risk_threshold_warning: int = int(os.getenv("RISK_THRESHOLD_WARNING", "1"))
    risk_threshold_high: int = int(os.getenv("RISK_THRESHOLD_HIGH", "3"))

    # --- Hospital finder ---
    # Search radius for the OpenStreetMap Overpass "nearby hospital"
    # search, centered on the patient's latest authorized location. No
    # API key/billing setting exists for this feature — see
    # app/services/hospital_service.py and docs/hospital-finder.md for
    # why Overpass was chosen specifically to avoid that entire class
    # of configuration (Google Places required a server-side API key,
    # a linked billing account, and per-key API restrictions, each of
    # which turned out to be a real source of setup friction).
    hospital_search_radius_meters: int = int(
        os.getenv("HOSPITAL_SEARCH_RADIUS_METERS", "5000")
    )

    # --- CORS Allowed Origins ---
    cors_allowed_origins: list[str] = [
        origin.strip()
        for origin in os.getenv(
            "CORS_ALLOWED_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000,https://localhost,capacitor://localhost,http://localhost",
        ).split(",")
        if origin.strip()
    ]

    # --- Mobile App & Firebase FCM Push ---
    app_version: str = os.getenv("APP_VERSION", "1.0.0")
    min_mobile_app_version: str = os.getenv("MIN_MOBILE_APP_VERSION", "1.0.0")
    firebase_service_account_path: str = os.getenv("FIREBASE_SERVICE_ACCOUNT_PATH", "")
    firebase_service_account_json: str = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON", "")

    # --- System / General ---
    default_timezone: str = os.getenv("DEFAULT_TIMEZONE", "Asia/Kolkata")
    scheduler_secret: str = os.getenv("SCHEDULER_SECRET", "")
    risk_cooldown_minutes: int = int(os.getenv("RISK_COOLDOWN_MINUTES", "15"))

    # --- Push Notifications & VAPID ---
    vapid_public_key: str = os.getenv("VAPID_PUBLIC_KEY", "")
    vapid_private_key: str = os.getenv("VAPID_PRIVATE_KEY", "")
    vapid_subject: str = os.getenv("VAPID_SUBJECT", "mailto:admin@example.com")

    # --- Battery & Device Status ---
    battery_low_percent: float = float(os.getenv("BATTERY_LOW_PERCENT", "20"))
    battery_critical_percent: float = float(os.getenv("BATTERY_CRITICAL_PERCENT", "10"))
    location_updates_stopped_after_minutes: int = int(
        os.getenv("LOCATION_UPDATES_STOPPED_AFTER_MINUTES", "5")
    )

    # --- Medication Schedules & Reminders ---
    medication_response_window_minutes: int = int(
        os.getenv("MEDICATION_RESPONSE_WINDOW_MINUTES", "30")
    )
    medication_max_snoozes: int = int(os.getenv("MEDICATION_MAX_SNOOZES", "3"))

    # --- SOS ---
    sos_cancel_window_seconds: int = int(os.getenv("SOS_CANCEL_WINDOW_SECONDS", "10"))

    # --- Advanced ML Settings ---
    ml_max_accuracy_meters: float = float(os.getenv("ML_MAX_ACCURACY_METERS", "100"))
    ml_max_plausible_speed_mps: float = float(os.getenv("ML_MAX_PLAUSIBLE_SPEED_MPS", "55"))
    ml_recent_window_minutes: int = int(os.getenv("ML_RECENT_WINDOW_MINUTES", "60"))

    # --- Hospital Finder Endpoints ---
    overpass_endpoints: list[str] = [
        e.strip()
        for e in os.getenv(
            "OVERPASS_ENDPOINTS",
            "https://overpass-api.de/api/interpreter,https://lz4.overpass-api.de/api/interpreter",
        ).split(",")
        if e.strip()
    ]

    # --- Demo Data Config ---
    demo_center_lat: float = float(os.getenv("DEMO_CENTER_LAT", "12.9716"))
    demo_center_lng: float = float(os.getenv("DEMO_CENTER_LNG", "77.5946"))
    demo_default_password: str = os.getenv("DEMO_DEFAULT_PASSWORD", "DemoPatient@123")
    geofence_outside_escalation_minutes: int = int(
        os.getenv("GEOFENCE_OUTSIDE_ESCALATION_MINUTES", "15")
    )
    geofence_hysteresis_meters: float = float(
        os.getenv("GEOFENCE_HYSTERESIS_METERS", "15.0")
    )
    geofence_hysteresis_seconds: int = int(
        os.getenv("GEOFENCE_HYSTERESIS_SECONDS", "10")
    )
    geofence_reminder_interval_minutes: int = int(
        os.getenv("GEOFENCE_REMINDER_INTERVAL_MINUTES", "10")
    )
    geofence_max_reminders: int = int(
        os.getenv("GEOFENCE_MAX_REMINDERS", "3")
    )

    def __init__(self) -> None:
        self._raw_database_url = os.getenv("DATABASE_URL")
        self._raw_jwt_secret_key = os.getenv("JWT_SECRET_KEY")

    def validate_startup(self) -> None:
        missing = []
        if not self._raw_database_url:
            missing.append("DATABASE_URL")
        if not self._raw_jwt_secret_key:
            missing.append("JWT_SECRET_KEY")
        if missing:
            raise RuntimeError(
                f"Missing REQUIRED configuration setting(s): {', '.join(missing)}. "
                "Please configure them in backend/.env."
            )

    @property
    def is_database_configured(self) -> bool:
        return bool(self._raw_database_url)

    @property
    def database_url(self) -> str:
        if not self._raw_database_url:
            raise RuntimeError(
                "DATABASE_URL is not set. Copy backend/.env.example to "
                "backend/.env and configure a real Neon connection string."
            )
        # Allow SQLite URLs for local development
        if self._raw_database_url.startswith("sqlite"):
            return self._raw_database_url
        return _to_async_sqlalchemy_url(self._raw_database_url)

    @property
    def is_jwt_configured(self) -> bool:
        return bool(self._raw_jwt_secret_key)

    @property
    def is_firebase_configured(self) -> bool:
        return bool(self.firebase_service_account_path or self.firebase_service_account_json)

    @property
    def jwt_secret_key(self) -> str:
        if not self._raw_jwt_secret_key:
            raise RuntimeError(
                "JWT_SECRET_KEY is not set. Copy backend/.env.example to "
                "backend/.env and configure a real secret (e.g. "
                "python -c \"import secrets; print(secrets.token_urlsafe(64))\")."
            )
        return self._raw_jwt_secret_key


settings = Settings()
