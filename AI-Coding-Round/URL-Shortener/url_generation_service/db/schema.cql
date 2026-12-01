CREATE TABLE IF NOT EXISTS urls_by_code (
    short_code  text PRIMARY KEY,
    external_id bigint,
    created_by  bigint,
    created_at  timestamp,
    long_url    text
);

CREATE TABLE IF NOT EXISTS url_clicks (
    url_id      bigint PRIMARY KEY,
    click_count counter
);
