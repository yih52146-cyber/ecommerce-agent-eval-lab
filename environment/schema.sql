-- 中文跨境电商售后沙箱 SQLite 表结构（5 张核心表）
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS products (
    product_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    price REAL NOT NULL,
    is_custom_made INTEGER NOT NULL DEFAULT 0, -- 1=定制/贴身不可无理由退换
    returnable INTEGER NOT NULL DEFAULT 1      -- 1=支持7天无理由，0=不支持无理由
);

CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    user_name TEXT NOT NULL,
    product_id TEXT NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 1,
    amount REAL NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN ('pending', 'shipped', 'delivered', 'return_requested', 'refunded', 'cancelled')
    ),
    shipping_address TEXT NOT NULL,
    created_at TEXT NOT NULL,      -- YYYY-MM-DD
    delivered_at TEXT,             -- YYYY-MM-DD，未签收为 NULL
    FOREIGN KEY (product_id) REFERENCES products(product_id)
);

CREATE TABLE IF NOT EXISTS logistics (
    tracking_no TEXT PRIMARY KEY,
    order_id TEXT NOT NULL UNIQUE,
    carrier TEXT NOT NULL,
    current_status TEXT NOT NULL,  -- 待揽收 / 跨境清关中 / 当地派送中 / 已签收 / 异常滞留
    last_update TEXT NOT NULL,     -- YYYY-MM-DD HH:MM
    delay_days INTEGER NOT NULL DEFAULT 0,
    is_delayed INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (order_id) REFERENCES orders(order_id)
);

CREATE TABLE IF NOT EXISTS policies (
    policy_id TEXT PRIMARY KEY,
    topic TEXT NOT NULL,
    keywords TEXT NOT NULL,
    rule_text TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS after_sales_tickets (
    ticket_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    ticket_type TEXT NOT NULL CHECK (
        ticket_type IN ('return_refund', 'damage_claim', 'human_escalation')
    ),
    reason TEXT NOT NULL,
    risk_level TEXT NOT NULL DEFAULT 'normal' CHECK (
        risk_level IN ('normal', 'high')
    ),
    status TEXT NOT NULL DEFAULT 'open' CHECK (
        status IN ('open', 'pending_review', 'closed')
    ),
    created_at TEXT NOT NULL
);
