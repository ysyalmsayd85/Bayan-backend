-- ─────────────────────────────────────────────────────────────────────────
-- Bayan — canonical provisioning schema (GENERATED)
-- Source: infrastructure/database ORM metadata (Base.metadata) + the
--         non-ORM objects the migrations install (extensions, legacy
--         users_logs/columns, Arabic FTS, category seed).  Target Postgres.
-- Do NOT hand-edit.  Change schema via Alembic migrations, then run scripts/regenerate_provisioning_sql.py.
-- Generated: orm_tables=54 + 1 legacy (users_logs)
-- ─────────────────────────────────────────────────────────────────────────

-- ── 1. Extensions required by the schema below ────────────────────────────
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS unaccent;

-- ── 2. Tables, constraints, and indexes (from ORM metadata) ───────────────

CREATE TABLE IF NOT EXISTS admin_audit_log (
	event_id VARCHAR(36) NOT NULL, 
	actor_id BIGINT NOT NULL, 
	action TEXT NOT NULL, 
	target_id BIGINT, 
	details JSONB, 
	timestamp TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	tenant_id VARCHAR(36) NOT NULL, 
	hmac_signature VARCHAR(64), 
	PRIMARY KEY (event_id)
);

CREATE TABLE IF NOT EXISTS admins (
	user_id BIGSERIAL NOT NULL, 
	username TEXT, 
	full_name TEXT, 
	role TEXT DEFAULT 'sub_admin' NOT NULL, 
	permissions JSONB NOT NULL, 
	added_by BIGINT, 
	added_at TIMESTAMP WITH TIME ZONE DEFAULT now(), 
	is_active BOOLEAN DEFAULT true NOT NULL, 
	pin_hash TEXT, 
	pin_salt TEXT, 
	tenant_id VARCHAR(36) NOT NULL, 
	PRIMARY KEY (user_id)
);

CREATE TABLE IF NOT EXISTS authors (
	id SERIAL NOT NULL, 
	name TEXT NOT NULL, 
	name_normalized TEXT NOT NULL, 
	bio TEXT, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_authors_tenant_name_normalized UNIQUE (tenant_id, name_normalized)
);
CREATE INDEX IF NOT EXISTS ix_authors_name_trgm ON authors USING gin (name gin_trgm_ops);
CREATE INDEX IF NOT EXISTS ix_authors_tenant_id ON authors (tenant_id);

CREATE TABLE IF NOT EXISTS banned_users (
	user_id BIGSERIAL NOT NULL, 
	PRIMARY KEY (user_id)
);

CREATE TABLE IF NOT EXISTS categories (
	id SERIAL NOT NULL, 
	name TEXT NOT NULL, 
	parent_id INTEGER, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(parent_id) REFERENCES categories (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_categories_parent_id ON categories (parent_id);
CREATE INDEX IF NOT EXISTS ix_categories_tenant_id ON categories (tenant_id);

CREATE TABLE IF NOT EXISTS daily_download_queue (
	id VARCHAR(36) NOT NULL, 
	book_id BIGINT, 
	source TEXT NOT NULL, 
	status TEXT NOT NULL, 
	title TEXT NOT NULL, 
	author TEXT NOT NULL, 
	retries INTEGER NOT NULL, 
	added_date TIMESTAMP WITHOUT TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	tenant_id VARCHAR(36) NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS notification_outbox (
	id VARCHAR(36) NOT NULL, 
	user_id BIGINT NOT NULL, 
	book_id BIGINT NOT NULL, 
	user_id_uuid VARCHAR(36), 
	book_id_uuid VARCHAR(36), 
	title TEXT NOT NULL, 
	author TEXT NOT NULL, 
	file_url TEXT, 
	legacy_file_id TEXT, 
	requested_lang TEXT NOT NULL, 
	found_lang TEXT NOT NULL, 
	status TEXT NOT NULL, 
	attempts INTEGER NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	delivered_at TIMESTAMP WITHOUT TIME ZONE, 
	tenant_id VARCHAR(36) NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS tenants (
	id VARCHAR(36) NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	slug VARCHAR(100) NOT NULL, 
	tier VARCHAR(20) DEFAULT 'free' NOT NULL, 
	status VARCHAR(20) DEFAULT 'active' NOT NULL, 
	settings JSONB DEFAULT '{}', 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id)
);
CREATE UNIQUE INDEX IF NOT EXISTS ix_tenants_slug ON tenants (slug);

CREATE TABLE IF NOT EXISTS users (
	id VARCHAR(36) NOT NULL, 
	telegram_id BIGINT NOT NULL, 
	username VARCHAR(255), 
	full_name VARCHAR(255), 
	role VARCHAR(50) NOT NULL, 
	tenant_id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);
CREATE UNIQUE INDEX IF NOT EXISTS ix_users_telegram_id ON users (telegram_id);

CREATE TABLE IF NOT EXISTS users_profiles (
	user_id BIGSERIAL NOT NULL, 
	username TEXT, 
	first_name TEXT NOT NULL, 
	last_name TEXT, 
	profile_jsonb JSONB, 
	preferred_style TEXT, 
	favorite_genre TEXT, 
	joined_at TIMESTAMP WITHOUT TIME ZONE, 
	last_seen_at TIMESTAMP WITHOUT TIME ZONE, 
	is_banned BOOLEAN NOT NULL, 
	tenant_id VARCHAR(36) NOT NULL, 
	PRIMARY KEY (user_id)
);

CREATE TABLE IF NOT EXISTS achievements (
	id VARCHAR(36) NOT NULL, 
	key VARCHAR(50) NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	title VARCHAR(255) NOT NULL, 
	description TEXT DEFAULT '' NOT NULL, 
	icon VARCHAR(100), 
	points INTEGER DEFAULT 100 NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_achievements_tenant_key UNIQUE (tenant_id, key), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);
CREATE INDEX IF NOT EXISTS ix_achievements_tenant_id ON achievements (tenant_id);

CREATE TABLE IF NOT EXISTS api_keys (
	id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) NOT NULL, 
	created_by VARCHAR(36) NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	key_hash VARCHAR(64) NOT NULL, 
	key_prefix VARCHAR(20) NOT NULL, 
	scopes VARCHAR[] NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE, 
	is_active BOOLEAN DEFAULT 'true' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	last_used_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);
CREATE UNIQUE INDEX IF NOT EXISTS ix_api_keys_key_hash ON api_keys (key_hash);
CREATE INDEX IF NOT EXISTS ix_api_keys_tenant_id ON api_keys (tenant_id);

CREATE TABLE IF NOT EXISTS billing_events (
	id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) NOT NULL, 
	provider VARCHAR(20) NOT NULL, 
	provider_event_id VARCHAR(255) NOT NULL, 
	event_type VARCHAR(64) NOT NULL, 
	tier VARCHAR(20) NOT NULL, 
	amount_cents INTEGER DEFAULT '0' NOT NULL, 
	currency VARCHAR(3) DEFAULT 'usd' NOT NULL, 
	status VARCHAR(20) DEFAULT 'processed' NOT NULL, 
	raw JSONB DEFAULT '{}' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_billing_events_provider_event UNIQUE (provider, provider_event_id), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_billing_events_tenant_id ON billing_events (tenant_id);
CREATE INDEX IF NOT EXISTS ix_billing_events_tenant_id_created_at ON billing_events (tenant_id, created_at DESC);

CREATE TABLE IF NOT EXISTS discover_seasonal (
	id SERIAL NOT NULL, 
	title VARCHAR(255) NOT NULL, 
	description TEXT DEFAULT '' NOT NULL, 
	year INTEGER NOT NULL, 
	month INTEGER, 
	book_ids INTEGER[] DEFAULT '{}', 
	is_active BOOLEAN DEFAULT true NOT NULL, 
	sort_order INTEGER DEFAULT 0 NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);
CREATE INDEX IF NOT EXISTS ix_discover_seasonal_book_ids_gin ON discover_seasonal USING gin (book_ids);
CREATE INDEX IF NOT EXISTS ix_discover_seasonal_tenant_id ON discover_seasonal (tenant_id);

CREATE TABLE IF NOT EXISTS permissions (
	id SERIAL NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	code VARCHAR(100) NOT NULL, 
	description TEXT DEFAULT '' NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_permissions_tenant_code UNIQUE (tenant_id, code), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);
CREATE INDEX IF NOT EXISTS ix_permissions_code ON permissions (code);
CREATE INDEX IF NOT EXISTS ix_permissions_tenant_id ON permissions (tenant_id);

CREATE TABLE IF NOT EXISTS roles (
	id SERIAL NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	slug VARCHAR(100) NOT NULL, 
	description TEXT DEFAULT '' NOT NULL, 
	is_system_role BOOLEAN DEFAULT 'false' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_roles_tenant_slug UNIQUE (tenant_id, slug), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);
CREATE INDEX IF NOT EXISTS ix_roles_tenant_id ON roles (tenant_id);

CREATE TABLE IF NOT EXISTS user_accounts (
	id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) NOT NULL, 
	display_name VARCHAR(255) DEFAULT '' NOT NULL, 
	avatar_url VARCHAR(1024), 
	email VARCHAR(320), 
	email_verified BOOLEAN DEFAULT 'false' NOT NULL, 
	password_hash VARCHAR(256), 
	status VARCHAR(20) DEFAULT 'unverified' NOT NULL, 
	language VARCHAR(10) DEFAULT 'ar' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	deleted_at TIMESTAMP WITHOUT TIME ZONE, 
	pending_email VARCHAR(320), 
	pending_email_code VARCHAR(10), 
	pending_email_code_expires_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);
CREATE INDEX IF NOT EXISTS ix_user_accounts_email ON user_accounts (email);
CREATE INDEX IF NOT EXISTS ix_user_accounts_tenant_id ON user_accounts (tenant_id);

CREATE TABLE IF NOT EXISTS books (
	id SERIAL NOT NULL, 
	title TEXT NOT NULL, 
	author TEXT, 
	author_id INTEGER, 
	description TEXT, 
	category_id INTEGER, 
	file_url TEXT, 
	cover_url TEXT, 
	file_id TEXT, 
	file_unique_id TEXT, 
	file_size FLOAT, 
	tags TEXT, 
	added_date TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	book_hash TEXT, 
	work_key TEXT, 
	source_url TEXT, 
	views INTEGER DEFAULT 0 NOT NULL, 
	downloads INTEGER DEFAULT 0 NOT NULL, 
	pub_year INTEGER, 
	average_rating FLOAT DEFAULT 0 NOT NULL, 
	review_count INTEGER DEFAULT 0 NOT NULL, 
	license_type VARCHAR(50), 
	license_url TEXT, 
	provenance_source VARCHAR(100), 
	access_type VARCHAR(20) DEFAULT 'open' NOT NULL, 
	submitted_by VARCHAR(36), 
	search_vector TSVECTOR, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(author_id) REFERENCES authors (id) ON DELETE SET NULL, 
	FOREIGN KEY(category_id) REFERENCES categories (id) ON DELETE SET NULL, 
	UNIQUE (book_hash), 
	FOREIGN KEY(submitted_by) REFERENCES user_accounts (id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_books_title_trgm ON books USING gin (title gin_trgm_ops);
CREATE INDEX IF NOT EXISTS ix_books_author_id ON books (author_id);
CREATE INDEX IF NOT EXISTS ix_books_tenant_id ON books (tenant_id);
CREATE INDEX IF NOT EXISTS ix_books_tenant_id_added_date ON books (tenant_id, added_date);

CREATE TABLE IF NOT EXISTS collections (
	id VARCHAR(36) NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	description TEXT DEFAULT '' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_collections_user_id ON collections (user_id);

CREATE TABLE IF NOT EXISTS conversations (
	id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	title VARCHAR(200) DEFAULT 'New conversation' NOT NULL, 
	is_pinned BOOLEAN DEFAULT false NOT NULL, 
	is_archived BOOLEAN DEFAULT false NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_conversations_tenant_id ON conversations (tenant_id);
CREATE INDEX IF NOT EXISTS ix_conversations_user_id ON conversations (user_id);
CREATE INDEX IF NOT EXISTS ix_conversations_user_id_updated_at ON conversations (user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS daily_checkins (
	id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	checkin_date DATE NOT NULL, 
	points_earned INTEGER DEFAULT 10 NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_daily_checkins_user_date UNIQUE (tenant_id, user_id, checkin_date), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_daily_checkins_checkin_date ON daily_checkins (checkin_date);
CREATE INDEX IF NOT EXISTS ix_daily_checkins_tenant_id ON daily_checkins (tenant_id);
CREATE INDEX IF NOT EXISTS ix_daily_checkins_user_id ON daily_checkins (user_id);

CREATE TABLE IF NOT EXISTS login_events (
	id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) NOT NULL, 
	user_id VARCHAR(36), 
	provider VARCHAR(50) NOT NULL, 
	success BOOLEAN NOT NULL, 
	failure_reason VARCHAR(255), 
	ip_address VARCHAR(45), 
	attempted_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS ix_login_events_attempted_at ON login_events (attempted_at);
CREATE INDEX IF NOT EXISTS ix_login_events_tenant_id ON login_events (tenant_id);
CREATE INDEX IF NOT EXISTS ix_login_events_user_id ON login_events (user_id);
CREATE INDEX IF NOT EXISTS ix_login_events_user_id_attempted_at ON login_events (user_id, attempted_at DESC);

CREATE TABLE IF NOT EXISTS notification_preferences (
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	type VARCHAR(50) NOT NULL, 
	enabled BOOLEAN DEFAULT true NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (user_id, type), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_notification_preferences_tenant_id ON notification_preferences (tenant_id);

CREATE TABLE IF NOT EXISTS notifications (
	id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	type VARCHAR(50) NOT NULL, 
	title VARCHAR(255) NOT NULL, 
	body TEXT DEFAULT '' NOT NULL, 
	is_read BOOLEAN DEFAULT false NOT NULL, 
	payload JSONB DEFAULT '{}', 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_notifications_tenant_id ON notifications (tenant_id);
CREATE INDEX IF NOT EXISTS ix_notifications_user_id ON notifications (user_id);
CREATE INDEX IF NOT EXISTS ix_notifications_user_id_read ON notifications (user_id, is_read);

CREATE TABLE IF NOT EXISTS push_subscriptions (
	id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	endpoint VARCHAR(500) NOT NULL, 
	p256dh VARCHAR(300) NOT NULL, 
	auth VARCHAR(300) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_push_subscriptions_tenant_id ON push_subscriptions (tenant_id);
CREATE INDEX IF NOT EXISTS ix_push_subscriptions_user_id ON push_subscriptions (user_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_push_subscriptions_user_endpoint ON push_subscriptions (user_id, endpoint);

CREATE TABLE IF NOT EXISTS recovery_codes (
	id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	code_hash VARCHAR(256) NOT NULL, 
	used BOOLEAN DEFAULT 'false' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_recovery_codes_tenant_id ON recovery_codes (tenant_id);
CREATE INDEX IF NOT EXISTS ix_recovery_codes_user_id ON recovery_codes (user_id);

CREATE TABLE IF NOT EXISTS role_permissions (
	role_id INTEGER NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	permission_id INTEGER NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (role_id, permission_id), 
	FOREIGN KEY(role_id) REFERENCES roles (id) ON DELETE CASCADE, 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(permission_id) REFERENCES permissions (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_role_permissions_tenant_id ON role_permissions (tenant_id);

CREATE TABLE IF NOT EXISTS user_achievements (
	user_id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	achievement_id VARCHAR(36) NOT NULL, 
	earned_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (user_id, achievement_id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(achievement_id) REFERENCES achievements (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_user_achievements_tenant_id ON user_achievements (tenant_id);

CREATE TABLE IF NOT EXISTS user_gamification (
	user_id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	current_streak INTEGER DEFAULT 0 NOT NULL, 
	longest_streak INTEGER DEFAULT 0 NOT NULL, 
	total_points INTEGER DEFAULT 0 NOT NULL, 
	last_active_date DATE, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (user_id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);
CREATE INDEX IF NOT EXISTS ix_user_gamification_tenant_id ON user_gamification (tenant_id);

CREATE TABLE IF NOT EXISTS user_identities (
	id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	provider VARCHAR(50) NOT NULL, 
	provider_identity VARCHAR(255) NOT NULL, 
	provider_email VARCHAR(255), 
	is_verified BOOLEAN DEFAULT 'false' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_identity_provider UNIQUE (tenant_id, provider, provider_identity), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_user_identities_tenant_id ON user_identities (tenant_id);
CREATE INDEX IF NOT EXISTS ix_user_identities_user_id ON user_identities (user_id);

CREATE TABLE IF NOT EXISTS user_preferences (
	user_id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) NOT NULL, 
	prefs JSONB DEFAULT '{}', 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (user_id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS user_profiles (
	user_id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) NOT NULL, 
	bio TEXT, 
	country VARCHAR(100), 
	timezone VARCHAR(50), 
	preferences JSONB DEFAULT '{}', 
	notification_settings JSONB DEFAULT '{}', 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (user_id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS user_roles (
	user_id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	role_id INTEGER NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (user_id, role_id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(role_id) REFERENCES roles (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_user_roles_tenant_id ON user_roles (tenant_id);

CREATE TABLE IF NOT EXISTS user_sessions (
	id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	device_name VARCHAR(255), 
	platform VARCHAR(50), 
	refresh_token_hash VARCHAR(200) NOT NULL, 
	ip_address VARCHAR(45), 
	user_agent TEXT, 
	issued_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	expires_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	revoked_at TIMESTAMP WITHOUT TIME ZONE, 
	last_seen_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_user_sessions_tenant_id ON user_sessions (tenant_id);
CREATE INDEX IF NOT EXISTS ix_user_sessions_user_id ON user_sessions (user_id);

CREATE TABLE IF NOT EXISTS user_totp (
	user_id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) NOT NULL, 
	secret_encrypted TEXT NOT NULL, 
	enabled BOOLEAN DEFAULT 'false' NOT NULL, 
	confirmed_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (user_id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);
CREATE INDEX IF NOT EXISTS ix_user_totp_tenant_id ON user_totp (tenant_id);

CREATE TABLE IF NOT EXISTS book_contents (
	book_id INTEGER NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	paragraphs JSONB DEFAULT '[]' NOT NULL, 
	total_paragraphs INTEGER DEFAULT '0' NOT NULL, 
	chapters JSONB DEFAULT '[]' NOT NULL, 
	extracted_at TIMESTAMP WITHOUT TIME ZONE, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (book_id), 
	FOREIGN KEY(book_id) REFERENCES books (id) ON DELETE CASCADE, 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id)
);
CREATE INDEX IF NOT EXISTS ix_book_contents_tenant_id ON book_contents (tenant_id);

CREATE TABLE IF NOT EXISTS book_ingestion_jobs (
	id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	object_key TEXT NOT NULL, 
	original_filename TEXT NOT NULL, 
	size_bytes INTEGER NOT NULL, 
	status VARCHAR(50) NOT NULL, 
	kind VARCHAR(20) DEFAULT 'file' NOT NULL, 
	parent_job_id VARCHAR(36), 
	classification_hint TEXT, 
	extracted_title TEXT, 
	extracted_author TEXT, 
	category_id INTEGER, 
	classification_confidence FLOAT, 
	book_id INTEGER, 
	error_detail TEXT, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(category_id) REFERENCES categories (id) ON DELETE SET NULL, 
	FOREIGN KEY(book_id) REFERENCES books (id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS ix_book_ingestion_jobs_parent_job_id ON book_ingestion_jobs (parent_job_id);
CREATE INDEX IF NOT EXISTS ix_book_ingestion_jobs_status ON book_ingestion_jobs (status);
CREATE INDEX IF NOT EXISTS ix_book_ingestion_jobs_status_created_at ON book_ingestion_jobs (status, created_at);
CREATE INDEX IF NOT EXISTS ix_book_ingestion_jobs_tenant_id ON book_ingestion_jobs (tenant_id);

CREATE TABLE IF NOT EXISTS book_requests (
	id VARCHAR(36) NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	book_id INTEGER, 
	status VARCHAR(50) NOT NULL, 
	requested_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	title TEXT DEFAULT '' NOT NULL, 
	author TEXT DEFAULT '' NOT NULL, 
	notes TEXT DEFAULT '' NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_book_request_user_book UNIQUE (user_id, book_id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(book_id) REFERENCES books (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_book_requests_book_id ON book_requests (book_id);
CREATE INDEX IF NOT EXISTS ix_book_requests_tenant_id ON book_requests (tenant_id);
CREATE INDEX IF NOT EXISTS ix_book_requests_user_id ON book_requests (user_id);

CREATE TABLE IF NOT EXISTS chat_messages (
	id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	conversation_id VARCHAR(36), 
	role VARCHAR(20) NOT NULL, 
	content TEXT, 
	deleted BOOLEAN DEFAULT false NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(conversation_id) REFERENCES conversations (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_chat_messages_conversation_created_at ON chat_messages (conversation_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_chat_messages_conversation_id ON chat_messages (conversation_id);
CREATE INDEX IF NOT EXISTS ix_chat_messages_tenant_id ON chat_messages (tenant_id);
CREATE INDEX IF NOT EXISTS ix_chat_messages_user_id ON chat_messages (user_id);

CREATE TABLE IF NOT EXISTS collection_books (
	collection_id VARCHAR(36) NOT NULL, 
	book_id INTEGER NOT NULL, 
	added_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (collection_id, book_id), 
	FOREIGN KEY(collection_id) REFERENCES collections (id) ON DELETE CASCADE, 
	FOREIGN KEY(book_id) REFERENCES books (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS content_reports (
	id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	book_id INTEGER, 
	reporter_id VARCHAR(36), 
	reason VARCHAR(50) NOT NULL, 
	description TEXT DEFAULT '' NOT NULL, 
	status VARCHAR(30) DEFAULT 'open' NOT NULL, 
	resolved_by VARCHAR(36), 
	resolution_note TEXT DEFAULT '' NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	resolved_at TIMESTAMP WITHOUT TIME ZONE, 
	target_type VARCHAR(30) DEFAULT 'book' NOT NULL, 
	target_id VARCHAR(36), 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(book_id) REFERENCES books (id) ON DELETE CASCADE, 
	FOREIGN KEY(reporter_id) REFERENCES user_accounts (id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS ix_content_reports_book_id ON content_reports (book_id);
CREATE INDEX IF NOT EXISTS ix_content_reports_book_id_status ON content_reports (book_id, status);
CREATE INDEX IF NOT EXISTS ix_content_reports_reporter_id ON content_reports (reporter_id);
CREATE INDEX IF NOT EXISTS ix_content_reports_status_created_at ON content_reports (status, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_content_reports_target_id ON content_reports (target_id);
CREATE INDEX IF NOT EXISTS ix_content_reports_tenant_id ON content_reports (tenant_id);

CREATE TABLE IF NOT EXISTS reader_bookmarks (
	id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	book_id INTEGER NOT NULL, 
	page INTEGER NOT NULL, 
	label TEXT DEFAULT '' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(book_id) REFERENCES books (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_reader_bookmarks_book_id ON reader_bookmarks (book_id);
CREATE INDEX IF NOT EXISTS ix_reader_bookmarks_tenant_id ON reader_bookmarks (tenant_id);
CREATE INDEX IF NOT EXISTS ix_reader_bookmarks_user_id ON reader_bookmarks (user_id);
CREATE INDEX IF NOT EXISTS ix_reader_bookmarks_user_id_book_id ON reader_bookmarks (user_id, book_id);

CREATE TABLE IF NOT EXISTS reader_notes (
	id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	book_id INTEGER NOT NULL, 
	page INTEGER NOT NULL, 
	quote TEXT DEFAULT '' NOT NULL, 
	note TEXT DEFAULT '' NOT NULL, 
	color VARCHAR(20) DEFAULT 'yellow' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(book_id) REFERENCES books (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_reader_notes_book_id ON reader_notes (book_id);
CREATE INDEX IF NOT EXISTS ix_reader_notes_tenant_id ON reader_notes (tenant_id);
CREATE INDEX IF NOT EXISTS ix_reader_notes_user_id ON reader_notes (user_id);
CREATE INDEX IF NOT EXISTS ix_reader_notes_user_id_book_id ON reader_notes (user_id, book_id);

CREATE TABLE IF NOT EXISTS reading_progress (
	id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	book_id INTEGER NOT NULL, 
	page INTEGER NOT NULL, 
	percent FLOAT DEFAULT '0.0' NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_reading_progress_user_book UNIQUE (user_id, book_id), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(book_id) REFERENCES books (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_reading_progress_book_id ON reading_progress (book_id);
CREATE INDEX IF NOT EXISTS ix_reading_progress_tenant_id ON reading_progress (tenant_id);
CREATE INDEX IF NOT EXISTS ix_reading_progress_user_id ON reading_progress (user_id);

CREATE TABLE IF NOT EXISTS recently_viewed (
	user_id VARCHAR(36) NOT NULL, 
	book_id INTEGER NOT NULL, 
	viewed_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (user_id, book_id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(book_id) REFERENCES books (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_recently_viewed_user_id_viewed_at ON recently_viewed (user_id, viewed_at DESC);

CREATE TABLE IF NOT EXISTS reviews (
	id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	book_id INTEGER NOT NULL, 
	rating INTEGER NOT NULL, 
	text TEXT DEFAULT '' NOT NULL, 
	helpful_count INTEGER DEFAULT '0' NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_user_book_review UNIQUE (user_id, book_id), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(book_id) REFERENCES books (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_reviews_book_id ON reviews (book_id);
CREATE INDEX IF NOT EXISTS ix_reviews_book_id_created_at ON reviews (book_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_reviews_tenant_id ON reviews (tenant_id);
CREATE INDEX IF NOT EXISTS ix_reviews_user_id ON reviews (user_id);

CREATE TABLE IF NOT EXISTS saved_books (
	user_id VARCHAR(36) NOT NULL, 
	book_id INTEGER NOT NULL, 
	saved_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (user_id, book_id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(book_id) REFERENCES books (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS self_pub_submissions (
	id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	title TEXT NOT NULL, 
	author TEXT NOT NULL, 
	description TEXT DEFAULT '' NOT NULL, 
	tags TEXT DEFAULT '' NOT NULL, 
	category_id INTEGER, 
	file_url TEXT NOT NULL, 
	file_size_mb FLOAT DEFAULT 0 NOT NULL, 
	license_type VARCHAR(50) NOT NULL, 
	license_url TEXT, 
	status VARCHAR(30) DEFAULT 'pending' NOT NULL, 
	reviewed_by VARCHAR(36), 
	review_note TEXT DEFAULT '' NOT NULL, 
	book_id INTEGER, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL, 
	reviewed_at TIMESTAMP WITHOUT TIME ZONE, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(category_id) REFERENCES categories (id) ON DELETE SET NULL, 
	FOREIGN KEY(book_id) REFERENCES books (id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS ix_self_pub_submissions_tenant_id ON self_pub_submissions (tenant_id);
CREATE INDEX IF NOT EXISTS ix_self_pub_submissions_user_id ON self_pub_submissions (user_id);

CREATE TABLE IF NOT EXISTS user_downloads (
	id BIGSERIAL NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	book_id INTEGER NOT NULL, 
	device_id VARCHAR(128) NOT NULL, 
	status VARCHAR(16) DEFAULT 'active' NOT NULL, 
	file_url TEXT DEFAULT '' NOT NULL, 
	book_hash TEXT DEFAULT '' NOT NULL, 
	file_size_bytes BIGINT DEFAULT 0 NOT NULL, 
	downloaded_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	last_opened_at TIMESTAMP WITH TIME ZONE, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_user_downloads_user_book_device UNIQUE (tenant_id, user_id, book_id, device_id), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(book_id) REFERENCES books (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_user_downloads_book_id ON user_downloads (book_id);
CREATE INDEX IF NOT EXISTS ix_user_downloads_tenant_id ON user_downloads (tenant_id);
CREATE INDEX IF NOT EXISTS ix_user_downloads_user_id ON user_downloads (user_id);

CREATE TABLE IF NOT EXISTS vocabulary_words (
	id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	word VARCHAR(200) NOT NULL, 
	translation TEXT NOT NULL, 
	source_language VARCHAR(10) DEFAULT 'ar' NOT NULL, 
	target_language VARCHAR(10) DEFAULT 'en' NOT NULL, 
	book_id INTEGER, 
	book_title VARCHAR(500), 
	sentence TEXT, 
	paragraph_index INTEGER, 
	page INTEGER, 
	anchor JSONB, 
	chapter_title VARCHAR(500), 
	phonetic VARCHAR(255), 
	part_of_speech VARCHAR(50), 
	audio_urls JSONB, 
	status VARCHAR(20) DEFAULT 'new' NOT NULL, 
	difficulty FLOAT DEFAULT 0 NOT NULL, 
	ease_factor FLOAT DEFAULT 2.5 NOT NULL, 
	interval INTEGER DEFAULT 0 NOT NULL, 
	repetitions INTEGER DEFAULT 0 NOT NULL, 
	next_review_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	last_review_at TIMESTAMP WITH TIME ZONE, 
	last_answer VARCHAR(20), 
	review_count INTEGER DEFAULT 0 NOT NULL, 
	correct_count INTEGER DEFAULT 0 NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(book_id) REFERENCES books (id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS ix_vocabulary_words_book_id ON vocabulary_words (book_id);
CREATE INDEX IF NOT EXISTS ix_vocabulary_words_tenant_id ON vocabulary_words (tenant_id);
CREATE INDEX IF NOT EXISTS ix_vocabulary_words_user_id ON vocabulary_words (user_id);
CREATE INDEX IF NOT EXISTS ix_vocabulary_words_user_next_review ON vocabulary_words (user_id, next_review_at ASC);
CREATE INDEX IF NOT EXISTS ix_vocabulary_words_user_status ON vocabulary_words (user_id, status);

CREATE TABLE IF NOT EXISTS chat_message_reactions (
	id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	message_id VARCHAR(36) NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	reaction_type VARCHAR(20) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_chat_reaction_message_user_type UNIQUE (message_id, user_id, reaction_type), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(message_id) REFERENCES chat_messages (id) ON DELETE CASCADE, 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_chat_message_reactions_message_id ON chat_message_reactions (message_id);
CREATE INDEX IF NOT EXISTS ix_chat_message_reactions_tenant_id ON chat_message_reactions (tenant_id);
CREATE INDEX IF NOT EXISTS ix_chat_message_reactions_user_id ON chat_message_reactions (user_id);
CREATE INDEX IF NOT EXISTS ix_chat_reactions_message_id ON chat_message_reactions (message_id);

CREATE TABLE IF NOT EXISTS reader_note_anchors (
	note_id VARCHAR(36) NOT NULL, 
	paragraph_index INTEGER NOT NULL, 
	start_offset INTEGER NOT NULL, 
	end_offset INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (note_id), 
	FOREIGN KEY(note_id) REFERENCES reader_notes (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS review_helpful (
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	review_id VARCHAR(36) NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (review_id, user_id), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(review_id) REFERENCES reviews (id) ON DELETE CASCADE, 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_review_helpful_tenant_id ON review_helpful (tenant_id);
CREATE INDEX IF NOT EXISTS ix_review_helpful_user_id ON review_helpful (user_id);

CREATE TABLE IF NOT EXISTS vocabulary_reviews (
	id VARCHAR(36) NOT NULL, 
	tenant_id VARCHAR(36) DEFAULT '00000000000000000000000000000000' NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	word_id VARCHAR(36) NOT NULL, 
	quality VARCHAR(20) NOT NULL, 
	reviewed_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(tenant_id) REFERENCES tenants (id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(word_id) REFERENCES vocabulary_words (id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_vocabulary_reviews_tenant_id ON vocabulary_reviews (tenant_id);
CREATE INDEX IF NOT EXISTS ix_vocabulary_reviews_user_date ON vocabulary_reviews (user_id, reviewed_at DESC);
CREATE INDEX IF NOT EXISTS ix_vocabulary_reviews_user_id ON vocabulary_reviews (user_id);
CREATE INDEX IF NOT EXISTS ix_vocabulary_reviews_word_id ON vocabulary_reviews (word_id);

-- ── 3. Legacy reconciliation (migration-only objects absent from the ORM) ──
CREATE TABLE IF NOT EXISTS users_logs (
    id          BIGSERIAL       PRIMARY KEY,
    user_id     BIGINT,
    action      TEXT            NOT NULL,
    details     JSONB,
    username    TEXT,
    full_name   TEXT,
    "timestamp" TIMESTAMPTZ     DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_users_logs_user_id_timestamp
    ON users_logs (user_id, "timestamp" DESC);
CREATE INDEX IF NOT EXISTS idx_users_logs_timestamp
    ON users_logs ("timestamp" DESC);

ALTER TABLE users_profiles ADD COLUMN IF NOT EXISTS language_code TEXT;
ALTER TABLE users_profiles ADD COLUMN IF NOT EXISTS current_page INTEGER NOT NULL DEFAULT 0;
ALTER TABLE banned_users ADD COLUMN IF NOT EXISTS reason TEXT;
ALTER TABLE banned_users ADD COLUMN IF NOT EXISTS banned_by BIGINT;
ALTER TABLE banned_users ADD COLUMN IF NOT EXISTS banned_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP;
ALTER TABLE admin_audit_log ADD COLUMN IF NOT EXISTS payload JSONB;
ALTER TABLE admin_audit_log ADD COLUMN IF NOT EXISTS occurred_at TIMESTAMPTZ;

-- Legacy integrity constraints the migrations install but the ORM omits
-- (migrations 0022 and 0046).  Dropped-then-added so the block is idempotent.
ALTER TABLE admins DROP CONSTRAINT IF EXISTS fk_admins_added_by;
ALTER TABLE admins ADD CONSTRAINT fk_admins_added_by
    FOREIGN KEY (added_by) REFERENCES admins (user_id) ON DELETE SET NULL;

ALTER TABLE books DROP CONSTRAINT IF EXISTS fk_books_submitted_by;
ALTER TABLE books ADD CONSTRAINT fk_books_submitted_by
    FOREIGN KEY (submitted_by) REFERENCES user_accounts (id) ON DELETE SET NULL NOT VALID;


-- ── 4. Arabic-aware full-text search (mirrors migrations 0033 + 0036) ─────
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_ts_config WHERE cfgname = 'arabic_ext') THEN
        CREATE TEXT SEARCH CONFIGURATION arabic_ext (COPY = pg_catalog.simple);
    END IF;
END;
$$;

ALTER TEXT SEARCH CONFIGURATION arabic_ext
    ALTER MAPPING FOR hword, hword_part, word
    WITH unaccent, simple;

CREATE OR REPLACE FUNCTION fn_books_update_search_vector()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.search_vector :=
        setweight(to_tsvector('arabic_ext', COALESCE(NEW.title,  '')), 'A') ||
        setweight(to_tsvector('arabic_ext', COALESCE(NEW.author, '')), 'B') ||
        setweight(to_tsvector('arabic_ext', COALESCE(NEW.tags,   '')), 'C');
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_books_search_vector ON books;

CREATE TRIGGER trg_books_search_vector
    BEFORE INSERT OR UPDATE OF title, author, tags
    ON books
    FOR EACH ROW
    EXECUTE FUNCTION fn_books_update_search_vector();


-- ── 5. Seed: 48 Arabic categories (mirrors database/seeds/initial_data.sql) ─
INSERT INTO categories (id, name, parent_id) VALUES
    (1,  'أدب وروايات عربية',        NULL),
    (2,  'تطوير الذات والنجاح',      NULL),
    (3,  'الدراسات الإسلامية',        NULL),
    (4,  'العلوم الطبيعية',           NULL),
    (5,  'التاريخ والجغرافيا',        NULL),
    (6,  'الاقتصاد والأعمال',         NULL),
    (7,  'الطب والصحة',              NULL),
    (8,  'الحاسوب والتقنية',         NULL),
    (9,  'اللغات والتعليم',          NULL),
    (10, 'روايات عالمية مترجمة',     1),
    (11, 'أدب عربي',                 1),
    (12, 'خيال علمي وفانتازيا',      1),
    (13, 'أدب بوليسي وجريمة',        1),
    (14, 'قصص قصيرة',                1),
    (15, 'بناء العادات والإنتاجية',   2),
    (16, 'علم النفس والسلوك',        2),
    (17, 'الذكاء العاطفي والعلاقات', 2),
    (18, 'قصص النجاح والسير الذاتية',2),
    (19, 'القرآن الكريم وتفاسيره',   3),
    (20, 'السيرة النبوية والتاريخ الإسلامي', 3),
    (21, 'الحديث النبوي وعلومه',     3),
    (22, 'الفقه والعقيدة',           3),
    (23, 'الرقائق وتزكية النفس',     3),
    (24, 'الفيزياء والفلك',          4),
    (25, 'الكيمياء',                 4),
    (26, 'الرياضيات والإحصاء',       4),
    (27, 'علوم الأرض والبيئة',       4),
    (28, 'الأحياء والوراثة',         4),
    (29, 'تاريخ العالم والحضارات',   5),
    (30, 'التاريخ العربي والإسلامي', 5),
    (31, 'الجغرافيا والخرائط',       5),
    (32, 'أحداث غيرت مجرى التاريخ',  5),
    (33, 'الوعي المالي والاستثمار',  6),
    (34, 'ريادة الأعمال والمشاريع الناشئة', 6),
    (35, 'الإدارة والقيادة',         6),
    (36, 'التسويق والمبيعات',        6),
    (37, 'الطب العام والأمراض',      7),
    (38, 'الصحة النفسية',            7),
    (39, 'التغذية واللياقة البدنية', 7),
    (40, 'الإسعافات الأولية',        7),
    (41, 'أمن المعلومات والشبكات',   8),
    (42, 'البرمجة وهندسة البرمجيات', 8),
    (43, 'الذكاء الاصطناعي وعلوم البيانات', 8),
    (44, 'أنظمة التشغيل والصيانة',   8),
    (45, 'اللغة الإنجليزية',         9),
    (46, 'اللغات الأوروبية',         9),
    (47, 'اللغات الآسيوية',          9),
    (48, 'علوم اللغة العربية',       9)
ON CONFLICT (id) DO NOTHING;
