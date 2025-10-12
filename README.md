RAG Smart Meter Support

Run locally

#Backend
cd backend
cp .env.example .env  # fill in real values
python -m app         # starts http://127.0.0.1:5500

#Frontend
cd frontend
cp .env.example .env  # set VITE_API_URL to backend
npm install
npm run dev           # opens http://localhost:5173

