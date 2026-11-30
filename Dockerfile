FROM node:22-alpine
WORKDIR /app
ENV NODE_ENV=production PORT=8080
COPY package.json server.mjs ./
COPY web ./web
EXPOSE 8080
USER node
CMD ["node", "server.mjs"]
