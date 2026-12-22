# platsuppslag.fly.dev skickar bara vidare till navet-api (se vidarekoppling.mjs). Sökmotorn och datan
# i det här repot används av navet; server.mjs finns kvar för lokal utveckling (npm start).
FROM node:22-alpine
WORKDIR /app
ENV NODE_ENV=production PORT=8080
COPY vidarekoppling.mjs ./
EXPOSE 8080
USER node
CMD ["node", "vidarekoppling.mjs"]
