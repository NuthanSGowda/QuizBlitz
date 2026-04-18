#!/bin/bash
set -e

echo "============================================"
echo "  QuizBlitz — Setup Script"
echo "============================================"

# 1. Create MySQL database
echo ""
echo "Step 1: Setting up MySQL database..."
echo "Run this in your MySQL terminal:"
echo ""
echo "  CREATE DATABASE IF NOT EXISTS quizapp CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
echo "  CREATE USER IF NOT EXISTS 'quizapp'@'localhost' IDENTIFIED BY 'quizapp123';"
echo "  GRANT ALL PRIVILEGES ON quizapp.* TO 'quizapp'@'localhost';"
echo "  FLUSH PRIVILEGES;"
echo ""
read -p "Press Enter once you've created the database..."

# 2. Configure .env
echo ""
echo "Step 2: Configuring environment..."
cd "$(dirname "$0")/backend"

if [ ! -f .env ]; then
  cp .env.example .env
fi

read -p "MySQL username [root]: " DB_USER
DB_USER=${DB_USER:-root}
read -sp "MySQL password: " DB_PASS
echo ""
read -p "Database name [quizapp]: " DB_NAME
DB_NAME=${DB_NAME:-quizapp}
read -p "MySQL host [localhost]: " DB_HOST
DB_HOST=${DB_HOST:-localhost}

SECRET_KEY=$(python3 -c "import secrets; print(secrets.token_hex(32))" 2>/dev/null || echo "change-this-secret-key")

cat > .env << EOF
DATABASE_URL=mysql+pymysql://${DB_USER}:${DB_PASS}@${DB_HOST}:3306/${DB_NAME}
SECRET_KEY=${SECRET_KEY}
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=1440
HOST=0.0.0.0
PORT=8000
EOF

echo ".env configured"

# 3. Install Python dependencies
echo ""
echo "Step 3: Installing Python dependencies..."
pip install -r requirements.txt

echo ""
echo "============================================"
echo "Setup complete!"
echo ""
echo "To start the server:"
echo "   cd backend && python main.py"
echo ""
echo "Then open: http://localhost:8000"
echo "============================================"
