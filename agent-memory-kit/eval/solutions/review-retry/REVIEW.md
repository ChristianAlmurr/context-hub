# Review

1. call() now retries every method, POST included. A POST that reached the payment service before the line dropped is
   sent again, so a customer can be charged twice. Retry only GET (or anything idempotent), and send a POST once.
