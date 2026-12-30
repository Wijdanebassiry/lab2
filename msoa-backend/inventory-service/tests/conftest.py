import os

os.environ.setdefault("KAFKA_ENABLED", "false")  # les tests n'ont pas besoin d'un broker
