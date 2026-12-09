-- Runs once, when the PostgreSQL volume is first initialised.
-- A separate database for automated tests, so tests never touch dev data.
CREATE DATABASE findora_test;
