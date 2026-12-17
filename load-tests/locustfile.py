import json
import os
from locust import HttpUser, task, between, SequentialTaskSet

class SignaFreeUser(SequentialTaskSet):
    def on_start(self):
        self.email = os.environ["LOCUST_TEST_EMAIL"]
        self.password = os.environ["LOCUST_TEST_PASSWORD"]
        self.headers = {}

        with self.client.post("/api/v1/auth/login",
                              json={"email": self.email, "password": self.password},
                              catch_response=True) as response:
            if response.status_code == 200:
                response.success()

                cookies = response.cookies.get_dict()
                cookie_string = "; ".join([f"{key}={value}" for key, value in cookies.items()])
                self.headers["Cookie"] = cookie_string
                print("✅ Login exitoso. Cookies inyectadas para las siguientes peticiones.")
            else:
                response.failure(f"Login falló: {response.status_code}")

    @task(3)
    def ver_categorias(self):

        with self.client.get("/api/v1/categorias", headers=self.headers, catch_response=True) as response:
            if response.status_code == 200:
                response.success()
            else:
                response.failure(f"Error categorias: {response.status_code}")

    @task(2)
    def ver_lecciones_de_categoria(self):

        with self.client.get("/api/v1/lecciones", headers=self.headers, catch_response=True) as response:
            if response.status_code == 200:
                response.success()
            else:
                response.failure(f"Error lecciones: {response.status_code}")

    @task(1)
    def ver_clases_de_leccion(self):

        leccion_id = 91
        with self.client.get(f"/api/v1/clases/leccion/{leccion_id}", headers=self.headers, catch_response=True) as response:
            if response.status_code == 200:
                response.success()
            else:
                response.failure(f"Error clases: {response.status_code}")

class WebsiteUser(HttpUser):
    wait_time = between(1, 3)
    tasks = [SignaFreeUser]