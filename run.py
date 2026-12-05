from app import create_app

# Create the application using the selected environment.
app = create_app()

if __name__ == "__main__":
    # Debug mode is controlled by the configuration class.
    app.run()