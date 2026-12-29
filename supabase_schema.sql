-- AgriTech PostgreSQL / Supabase Schema (22 tables, 72 indexes)
-- Run inside Supabase Dashboard -> SQL Editor if you want to pre-create tables manually.
-- Note: AgriTech also auto-creates missing tables on Vercel startup when DATABASE_URL is set.

CREATE TABLE IF NOT EXISTS diseases_kb (
	id SERIAL NOT NULL, 
	class_key VARCHAR(140) NOT NULL, 
	crop_name VARCHAR(100) NOT NULL, 
	disease_name_en VARCHAR(160) NOT NULL, 
	disease_name_hi VARCHAR(160), 
	disease_name_gu VARCHAR(160), 
	summary_en TEXT NOT NULL, 
	summary_hi TEXT, 
	summary_gu TEXT, 
	symptoms_en TEXT NOT NULL, 
	symptoms_hi TEXT, 
	symptoms_gu TEXT, 
	immediate_steps_en TEXT NOT NULL, 
	immediate_steps_hi TEXT, 
	immediate_steps_gu TEXT, 
	prevention_en TEXT NOT NULL, 
	prevention_hi TEXT, 
	prevention_gu TEXT, 
	verified_treatment_en TEXT, 
	verified_treatment_hi TEXT, 
	verified_treatment_gu TEXT, 
	safety_warnings_en TEXT, 
	safety_warnings_hi TEXT, 
	safety_warnings_gu TEXT, 
	severity_guidance VARCHAR(40), 
	source_reference VARCHAR(255) NOT NULL, 
	last_reviewed_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS knowledge_articles (
	id SERIAL NOT NULL, 
	slug VARCHAR(120) NOT NULL, 
	category VARCHAR(60) NOT NULL, 
	crop_name VARCHAR(80), 
	title_en VARCHAR(200) NOT NULL, 
	title_hi VARCHAR(200), 
	title_gu VARCHAR(200), 
	answer_en TEXT NOT NULL, 
	answer_hi TEXT, 
	answer_gu TEXT, 
	source_reference VARCHAR(255) NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS mandi_price_history (
	id SERIAL NOT NULL, 
	commodity VARCHAR(100) NOT NULL, 
	district VARCHAR(80) NOT NULL, 
	market_name VARCHAR(120) NOT NULL, 
	modal_price FLOAT NOT NULL, 
	unit VARCHAR(30) NOT NULL, 
	price_date VARCHAR(20) NOT NULL, 
	source VARCHAR(80) NOT NULL, 
	is_demo BOOLEAN NOT NULL, 
	recorded_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS mandi_prices_cache (
	id SERIAL NOT NULL, 
	commodity VARCHAR(100) NOT NULL, 
	variety VARCHAR(100), 
	market_name VARCHAR(120) NOT NULL, 
	district VARCHAR(80) NOT NULL, 
	state VARCHAR(80) NOT NULL, 
	min_price FLOAT, 
	max_price FLOAT, 
	modal_price FLOAT NOT NULL, 
	unit VARCHAR(30) NOT NULL, 
	price_date VARCHAR(30) NOT NULL, 
	source VARCHAR(80) NOT NULL, 
	update_frequency VARCHAR(40) NOT NULL, 
	fetched_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	is_demo BOOLEAN NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS users (
	id SERIAL NOT NULL, 
	role VARCHAR(20) NOT NULL, 
	full_name VARCHAR(120) NOT NULL, 
	email VARCHAR(160), 
	phone VARCHAR(30), 
	password_hash VARCHAR(255) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	preferred_language VARCHAR(5) NOT NULL, 
	preferred_theme VARCHAR(10) NOT NULL, 
	notifications_enabled BOOLEAN NOT NULL, 
	state VARCHAR(80) NOT NULL, 
	district VARCHAR(80), 
	city_village VARCHAR(100), 
	latitude FLOAT, 
	longitude FLOAT, 
	is_demo BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	last_login_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS weather_cache (
	id SERIAL NOT NULL, 
	location_key VARCHAR(120) NOT NULL, 
	district VARCHAR(80) NOT NULL, 
	provider VARCHAR(80) NOT NULL, 
	forecast_period VARCHAR(80) NOT NULL, 
	payload_json TEXT NOT NULL, 
	fetched_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	expires_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	is_demo BOOLEAN NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS audit_logs (
	id SERIAL NOT NULL, 
	actor_id INTEGER, 
	action VARCHAR(80) NOT NULL, 
	target_type VARCHAR(50) NOT NULL, 
	target_id VARCHAR(60), 
	details_json TEXT, 
	ip_address VARCHAR(64), 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS buyer_offers (
	id SERIAL NOT NULL, 
	buyer_id INTEGER NOT NULL, 
	crop_name VARCHAR(100) NOT NULL, 
	variety VARCHAR(100), 
	quantity FLOAT NOT NULL, 
	quantity_unit VARCHAR(30) NOT NULL, 
	price_per_unit FLOAT NOT NULL, 
	price_unit VARCHAR(30) NOT NULL, 
	district VARCHAR(80) NOT NULL, 
	city_village VARCHAR(100), 
	valid_until TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	notes TEXT, 
	status VARCHAR(20) NOT NULL, 
	verification_status VARCHAR(30) NOT NULL, 
	reviewed_by INTEGER, 
	reviewed_at TIMESTAMP WITHOUT TIME ZONE, 
	rejection_reason VARCHAR(255), 
	is_demo BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(buyer_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(reviewed_by) REFERENCES users (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS buyer_profiles (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	business_name VARCHAR(140) NOT NULL, 
	contact_person VARCHAR(120), 
	district VARCHAR(80), 
	city_village VARCHAR(100), 
	address VARCHAR(255), 
	verification_status VARCHAR(30) NOT NULL, 
	verified_by INTEGER, 
	verified_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	UNIQUE (user_id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(verified_by) REFERENCES users (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS content_reports (
	id SERIAL NOT NULL, 
	reporter_id INTEGER NOT NULL, 
	target_type VARCHAR(40) NOT NULL, 
	target_id INTEGER NOT NULL, 
	reason VARCHAR(255) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	resolved_by INTEGER, 
	resolution_note VARCHAR(255), 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(reporter_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(resolved_by) REFERENCES users (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS crop_recommendations (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	district VARCHAR(80) NOT NULL, 
	season VARCHAR(40), 
	soil_type VARCHAR(60), 
	ph FLOAT, 
	nitrogen FLOAT, 
	phosphorus FLOAT, 
	potassium FLOAT, 
	temperature FLOAT, 
	humidity FLOAT, 
	rainfall FLOAT, 
	water_availability VARCHAR(40), 
	input_sources_json TEXT NOT NULL, 
	recommendations_json TEXT NOT NULL, 
	is_demo BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS farmer_profiles (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	primary_crop VARCHAR(100), 
	experience_years INTEGER, 
	notes TEXT, 
	PRIMARY KEY (id), 
	UNIQUE (user_id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS farms (
	id SERIAL NOT NULL, 
	farmer_id INTEGER NOT NULL, 
	farm_name VARCHAR(120) NOT NULL, 
	area_acres FLOAT, 
	soil_type VARCHAR(60), 
	irrigation_source VARCHAR(60), 
	primary_crops VARCHAR(200), 
	district VARCHAR(80), 
	city_village VARCHAR(100), 
	is_demo BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(farmer_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS notifications (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	category VARCHAR(40) NOT NULL, 
	severity VARCHAR(20) NOT NULL, 
	title VARCHAR(180) NOT NULL, 
	message TEXT NOT NULL, 
	link_url VARCHAR(255), 
	source_label VARCHAR(120), 
	is_read BOOLEAN NOT NULL, 
	is_demo BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS shop_products (
	id SERIAL NOT NULL, 
	shop_id INTEGER NOT NULL, 
	category VARCHAR(30) NOT NULL, 
	product_name VARCHAR(140) NOT NULL, 
	brand VARCHAR(100), 
	crop_use_notes TEXT, 
	pack_size VARCHAR(50) NOT NULL, 
	unit VARCHAR(30) NOT NULL, 
	price FLOAT NOT NULL, 
	currency VARCHAR(10) NOT NULL, 
	availability_status VARCHAR(30) NOT NULL, 
	verification_status VARCHAR(30) NOT NULL, 
	reviewed_by INTEGER, 
	reviewed_at TIMESTAMP WITHOUT TIME ZONE, 
	rejection_reason VARCHAR(255), 
	is_active BOOLEAN NOT NULL, 
	is_demo BOOLEAN NOT NULL, 
	last_updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(shop_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(reviewed_by) REFERENCES users (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS shop_profiles (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	shop_name VARCHAR(140) NOT NULL, 
	categories VARCHAR(180) NOT NULL, 
	district VARCHAR(80), 
	city_village VARCHAR(100), 
	address VARCHAR(255), 
	public_phone VARCHAR(30), 
	latitude FLOAT, 
	longitude FLOAT, 
	verification_status VARCHAR(30) NOT NULL, 
	verified_by INTEGER, 
	verified_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	UNIQUE (user_id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(verified_by) REFERENCES users (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS disease_analyses (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	farm_id INTEGER, 
	image_filename VARCHAR(180) NOT NULL, 
	image_quality_status VARCHAR(30) NOT NULL, 
	image_quality_notes VARCHAR(255), 
	predicted_class VARCHAR(140), 
	confidence FLOAT, 
	top_predictions_json TEXT, 
	status VARCHAR(30) NOT NULL, 
	inference_mode VARCHAR(30) NOT NULL, 
	is_demo BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(farm_id) REFERENCES farms (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS enquiries (
	id SERIAL NOT NULL, 
	sender_id INTEGER NOT NULL, 
	target_user_id INTEGER NOT NULL, 
	target_role VARCHAR(20) NOT NULL, 
	offer_id INTEGER, 
	product_id INTEGER, 
	message TEXT NOT NULL, 
	contact_preference VARCHAR(120), 
	status VARCHAR(20) NOT NULL, 
	reply_message TEXT, 
	is_demo BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(sender_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(target_user_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(offer_id) REFERENCES buyer_offers (id) ON DELETE SET NULL, 
	FOREIGN KEY(product_id) REFERENCES shop_products (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS farm_crops (
	id SERIAL NOT NULL, 
	farmer_id INTEGER NOT NULL, 
	farm_id INTEGER, 
	crop_name VARCHAR(100) NOT NULL, 
	variety VARCHAR(100), 
	season VARCHAR(30), 
	sowing_date VARCHAR(20), 
	growth_stage VARCHAR(60) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	notes TEXT, 
	is_demo BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(farmer_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(farm_id) REFERENCES farms (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS farming_activities (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	farm_id INTEGER, 
	activity_type VARCHAR(40) NOT NULL, 
	title VARCHAR(180) NOT NULL, 
	details TEXT, 
	is_demo BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(farm_id) REFERENCES farms (id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS enquiry_messages (
	id SERIAL NOT NULL, 
	enquiry_id INTEGER NOT NULL, 
	author_id INTEGER NOT NULL, 
	body TEXT NOT NULL, 
	is_demo BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(enquiry_id) REFERENCES enquiries (id) ON DELETE CASCADE, 
	FOREIGN KEY(author_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS treatment_plans (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	analysis_id INTEGER, 
	farm_crop_id INTEGER, 
	disease_key VARCHAR(140) NOT NULL, 
	title VARCHAR(180) NOT NULL, 
	steps_json TEXT NOT NULL, 
	source_reference VARCHAR(255) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	is_demo BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(analysis_id) REFERENCES disease_analyses (id) ON DELETE SET NULL, 
	FOREIGN KEY(farm_crop_id) REFERENCES farm_crops (id) ON DELETE SET NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS ix_diseases_kb_class_key ON diseases_kb (class_key);
CREATE INDEX IF NOT EXISTS ix_diseases_kb_crop_name ON diseases_kb (crop_name);
CREATE INDEX IF NOT EXISTS ix_knowledge_articles_category ON knowledge_articles (category);
CREATE INDEX IF NOT EXISTS ix_knowledge_articles_crop_name ON knowledge_articles (crop_name);
CREATE UNIQUE INDEX IF NOT EXISTS ix_knowledge_articles_slug ON knowledge_articles (slug);
CREATE INDEX IF NOT EXISTS ix_mandi_price_history_commodity ON mandi_price_history (commodity);
CREATE INDEX IF NOT EXISTS ix_mandi_price_history_district ON mandi_price_history (district);
CREATE INDEX IF NOT EXISTS ix_mandi_price_history_is_demo ON mandi_price_history (is_demo);
CREATE INDEX IF NOT EXISTS ix_mandi_price_history_price_date ON mandi_price_history (price_date);
CREATE INDEX IF NOT EXISTS ix_mandi_prices_cache_commodity ON mandi_prices_cache (commodity);
CREATE INDEX IF NOT EXISTS ix_mandi_prices_cache_district ON mandi_prices_cache (district);
CREATE INDEX IF NOT EXISTS ix_mandi_prices_cache_is_demo ON mandi_prices_cache (is_demo);
CREATE INDEX IF NOT EXISTS ix_users_district ON users (district);
CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users (email);
CREATE INDEX IF NOT EXISTS ix_users_is_demo ON users (is_demo);
CREATE UNIQUE INDEX IF NOT EXISTS ix_users_phone ON users (phone);
CREATE INDEX IF NOT EXISTS ix_users_role ON users (role);
CREATE INDEX IF NOT EXISTS ix_users_status ON users (status);
CREATE INDEX IF NOT EXISTS ix_weather_cache_is_demo ON weather_cache (is_demo);
CREATE UNIQUE INDEX IF NOT EXISTS ix_weather_cache_location_key ON weather_cache (location_key);
CREATE INDEX IF NOT EXISTS ix_audit_logs_action ON audit_logs (action);
CREATE INDEX IF NOT EXISTS ix_audit_logs_actor_id ON audit_logs (actor_id);
CREATE INDEX IF NOT EXISTS ix_audit_logs_created_at ON audit_logs (created_at);
CREATE INDEX IF NOT EXISTS ix_buyer_offers_buyer_id ON buyer_offers (buyer_id);
CREATE INDEX IF NOT EXISTS ix_buyer_offers_crop_name ON buyer_offers (crop_name);
CREATE INDEX IF NOT EXISTS ix_buyer_offers_district ON buyer_offers (district);
CREATE INDEX IF NOT EXISTS ix_buyer_offers_is_demo ON buyer_offers (is_demo);
CREATE INDEX IF NOT EXISTS ix_buyer_offers_status ON buyer_offers (status);
CREATE INDEX IF NOT EXISTS ix_buyer_offers_valid_until ON buyer_offers (valid_until);
CREATE INDEX IF NOT EXISTS ix_buyer_offers_verification_status ON buyer_offers (verification_status);
CREATE INDEX IF NOT EXISTS ix_buyer_profiles_district ON buyer_profiles (district);
CREATE INDEX IF NOT EXISTS ix_buyer_profiles_verification_status ON buyer_profiles (verification_status);
CREATE INDEX IF NOT EXISTS ix_content_reports_status ON content_reports (status);
CREATE INDEX IF NOT EXISTS ix_crop_recommendations_is_demo ON crop_recommendations (is_demo);
CREATE INDEX IF NOT EXISTS ix_crop_recommendations_user_id ON crop_recommendations (user_id);
CREATE INDEX IF NOT EXISTS ix_farms_farmer_id ON farms (farmer_id);
CREATE INDEX IF NOT EXISTS ix_farms_is_demo ON farms (is_demo);
CREATE INDEX IF NOT EXISTS ix_notifications_category ON notifications (category);
CREATE INDEX IF NOT EXISTS ix_notifications_created_at ON notifications (created_at);
CREATE INDEX IF NOT EXISTS ix_notifications_is_demo ON notifications (is_demo);
CREATE INDEX IF NOT EXISTS ix_notifications_is_read ON notifications (is_read);
CREATE INDEX IF NOT EXISTS ix_notifications_user_id ON notifications (user_id);
CREATE INDEX IF NOT EXISTS ix_shop_products_category ON shop_products (category);
CREATE INDEX IF NOT EXISTS ix_shop_products_is_active ON shop_products (is_active);
CREATE INDEX IF NOT EXISTS ix_shop_products_is_demo ON shop_products (is_demo);
CREATE INDEX IF NOT EXISTS ix_shop_products_product_name ON shop_products (product_name);
CREATE INDEX IF NOT EXISTS ix_shop_products_shop_id ON shop_products (shop_id);
CREATE INDEX IF NOT EXISTS ix_shop_products_verification_status ON shop_products (verification_status);
CREATE INDEX IF NOT EXISTS ix_shop_profiles_district ON shop_profiles (district);
CREATE INDEX IF NOT EXISTS ix_shop_profiles_verification_status ON shop_profiles (verification_status);
CREATE INDEX IF NOT EXISTS ix_disease_analyses_created_at ON disease_analyses (created_at);
CREATE INDEX IF NOT EXISTS ix_disease_analyses_is_demo ON disease_analyses (is_demo);
CREATE INDEX IF NOT EXISTS ix_disease_analyses_predicted_class ON disease_analyses (predicted_class);
CREATE INDEX IF NOT EXISTS ix_disease_analyses_user_id ON disease_analyses (user_id);
CREATE INDEX IF NOT EXISTS ix_enquiries_is_demo ON enquiries (is_demo);
CREATE INDEX IF NOT EXISTS ix_enquiries_sender_id ON enquiries (sender_id);
CREATE INDEX IF NOT EXISTS ix_enquiries_status ON enquiries (status);
CREATE INDEX IF NOT EXISTS ix_enquiries_target_user_id ON enquiries (target_user_id);
CREATE INDEX IF NOT EXISTS ix_farm_crops_crop_name ON farm_crops (crop_name);
CREATE INDEX IF NOT EXISTS ix_farm_crops_farm_id ON farm_crops (farm_id);
CREATE INDEX IF NOT EXISTS ix_farm_crops_farmer_id ON farm_crops (farmer_id);
CREATE INDEX IF NOT EXISTS ix_farm_crops_is_demo ON farm_crops (is_demo);
CREATE INDEX IF NOT EXISTS ix_farm_crops_status ON farm_crops (status);
CREATE INDEX IF NOT EXISTS ix_farming_activities_activity_type ON farming_activities (activity_type);
CREATE INDEX IF NOT EXISTS ix_farming_activities_created_at ON farming_activities (created_at);
CREATE INDEX IF NOT EXISTS ix_farming_activities_is_demo ON farming_activities (is_demo);
CREATE INDEX IF NOT EXISTS ix_farming_activities_user_id ON farming_activities (user_id);
CREATE INDEX IF NOT EXISTS ix_enquiry_messages_enquiry_id ON enquiry_messages (enquiry_id);
CREATE INDEX IF NOT EXISTS ix_enquiry_messages_is_demo ON enquiry_messages (is_demo);
CREATE INDEX IF NOT EXISTS ix_treatment_plans_is_demo ON treatment_plans (is_demo);
CREATE INDEX IF NOT EXISTS ix_treatment_plans_status ON treatment_plans (status);
CREATE INDEX IF NOT EXISTS ix_treatment_plans_user_id ON treatment_plans (user_id);

-- Real-time Agricultural Shop Inventory & Audit History
CREATE TABLE IF NOT EXISTS shop_inventories (
	id SERIAL NOT NULL,
	shop_id INTEGER NOT NULL,
	product_id INTEGER NOT NULL,
	quantity FLOAT NOT NULL DEFAULT 0,
	low_stock_threshold FLOAT NOT NULL DEFAULT 5,
	unit VARCHAR(30) NOT NULL DEFAULT 'pack',
	selling_price FLOAT NOT NULL,
	stock_status VARCHAR(30) NOT NULL DEFAULT 'in_stock',
	source_type VARCHAR(30) NOT NULL DEFAULT 'owner_manual',
	last_updated TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
	PRIMARY KEY (id),
	UNIQUE (product_id),
	FOREIGN KEY(shop_id) REFERENCES users (id) ON DELETE CASCADE,
	FOREIGN KEY(product_id) REFERENCES shop_products (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS stock_history (
	id SERIAL NOT NULL,
	shop_id INTEGER NOT NULL,
	product_id INTEGER NOT NULL,
	actor_id INTEGER,
	change_type VARCHAR(30) NOT NULL,
	quantity_delta FLOAT NOT NULL DEFAULT 0,
	quantity_before FLOAT NOT NULL DEFAULT 0,
	quantity_after FLOAT NOT NULL DEFAULT 0,
	note VARCHAR(255),
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
	PRIMARY KEY (id),
	FOREIGN KEY(shop_id) REFERENCES users (id) ON DELETE CASCADE,
	FOREIGN KEY(product_id) REFERENCES shop_products (id) ON DELETE CASCADE,
	FOREIGN KEY(actor_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS ix_shop_inventories_shop_id ON shop_inventories (shop_id);
CREATE UNIQUE INDEX IF NOT EXISTS ix_shop_inventories_product_id ON shop_inventories (product_id);
CREATE INDEX IF NOT EXISTS ix_shop_inventories_stock_status ON shop_inventories (stock_status);
CREATE INDEX IF NOT EXISTS ix_shop_inventories_last_updated ON shop_inventories (last_updated);
CREATE INDEX IF NOT EXISTS ix_stock_history_shop_id ON stock_history (shop_id);
CREATE INDEX IF NOT EXISTS ix_stock_history_product_id ON stock_history (product_id);
CREATE INDEX IF NOT EXISTS ix_stock_history_change_type ON stock_history (change_type);
CREATE INDEX IF NOT EXISTS ix_stock_history_created_at ON stock_history (created_at);

-- Supabase Row Level Security (RLS) for Shop Inventory & Public Discovery
ALTER TABLE shop_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE shop_products ENABLE ROW LEVEL SECURITY;
ALTER TABLE shop_inventories ENABLE ROW LEVEL SECURITY;
ALTER TABLE stock_history ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Public read approved shops" ON shop_profiles;
CREATE POLICY "Public read approved shops" ON shop_profiles
	FOR SELECT USING (verification_status = 'approved');

DROP POLICY IF EXISTS "Public read approved products" ON shop_products;
CREATE POLICY "Public read approved products" ON shop_products
	FOR SELECT USING (is_active = TRUE AND verification_status = 'approved');

DROP POLICY IF EXISTS "Public read approved inventory" ON shop_inventories;
CREATE POLICY "Public read approved inventory" ON shop_inventories
	FOR SELECT USING (
		EXISTS (
			SELECT 1 FROM shop_products sp
			JOIN shop_profiles prof ON prof.user_id = sp.shop_id
			WHERE sp.id = shop_inventories.product_id
			  AND sp.is_active = TRUE
			  AND sp.verification_status = 'approved'
			  AND prof.verification_status = 'approved'
		)
	);

DROP POLICY IF EXISTS "Shop owner manage own inventory" ON shop_inventories;
CREATE POLICY "Shop owner manage own inventory" ON shop_inventories
	FOR ALL USING (auth.uid()::text = shop_id::text);

DROP POLICY IF EXISTS "Shop owner read own stock history" ON stock_history;
CREATE POLICY "Shop owner read own stock history" ON stock_history
	FOR SELECT USING (auth.uid()::text = shop_id::text);

-- Enable Supabase Realtime publication for live farmer stock updates
DO $$
BEGIN
	IF EXISTS (SELECT 1 FROM pg_publication WHERE pubname = 'supabase_realtime') THEN
		ALTER PUBLICATION supabase_realtime ADD TABLE shop_inventories;
		ALTER PUBLICATION supabase_realtime ADD TABLE shop_products;
	END IF;
EXCEPTION WHEN duplicate_object THEN
	NULL;
END $$;

-- Persisted Disease Risk & Early Warning Alerts linked to AI scans & weather
CREATE TABLE IF NOT EXISTS disease_risk_alerts (
	id SERIAL NOT NULL,
	user_id INTEGER NOT NULL,
	analysis_id INTEGER,
	farm_crop_id INTEGER,
	disease_key VARCHAR(140) NOT NULL,
	disease_name VARCHAR(180) NOT NULL,
	crop_name VARCHAR(100),
	risk_level VARCHAR(20) NOT NULL DEFAULT 'low',
	risk_score INTEGER NOT NULL DEFAULT 0,
	reason TEXT NOT NULL,
	weather_factors_json TEXT NOT NULL DEFAULT '{}',
	preventive_action TEXT NOT NULL,
	status VARCHAR(20) NOT NULL DEFAULT 'active',
	is_demo BOOLEAN NOT NULL DEFAULT FALSE,
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
	updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
	PRIMARY KEY (id),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
	FOREIGN KEY(analysis_id) REFERENCES disease_analyses (id) ON DELETE SET NULL,
	FOREIGN KEY(farm_crop_id) REFERENCES farm_crops (id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS ix_disease_risk_alerts_user_id ON disease_risk_alerts (user_id);
CREATE INDEX IF NOT EXISTS ix_disease_risk_alerts_disease_key ON disease_risk_alerts (disease_key);
CREATE INDEX IF NOT EXISTS ix_disease_risk_alerts_risk_level ON disease_risk_alerts (risk_level);
CREATE INDEX IF NOT EXISTS ix_disease_risk_alerts_status ON disease_risk_alerts (status);

