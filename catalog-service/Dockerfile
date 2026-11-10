FROM node:22-slim
WORKDIR /app
COPY package*.json ./
RUN npm ci --omit=dev
COPY server.js catalog.db ./
ENV HOST=0.0.0.0 \
    PORT=8082 \
    FRONTEND_ORIGIN=http://localhost:5173
EXPOSE 8082
CMD ["node", "server.js"]
