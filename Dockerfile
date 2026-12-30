# Official lightweight Apify Python image (pure HTTP — no heavy browser binaries needed)
FROM apify/actor-python:3.12

# Copy and install Python dependencies
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy Actor source code
COPY . ./

# Run Actor
CMD ["python3", "-m", "src"]
