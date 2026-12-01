from app import create_app

app = create_app()

if __name__ == "__main__":
    # host="0.0.0.0" allows physical phones on the same Wi-Fi to reach this server
    app.run(host="0.0.0.0", port=5000, debug=True)

