.PHONY: all proto-py proto-go install-py install-go setup run-server run-client clean

all: setup proto-py proto-go

setup: install-py install-go
	# Install Go plugins for protoc
	go install google.golang.org/protobuf/cmd/protoc-gen-go@latest
	go install google.golang.org/grpc/cmd/protoc-gen-go-grpc@latest
	# Ensure local bin is in path for protoc plugins
	export PATH=$PATH:$(go env GOPATH)/bin

install-py:
	uv sync

install-go:
	# Dependencies are already managed by go.mod
	cd client && go mod tidy

proto-py:
	# Generate Python gRPC code
	uv run python -m grpc_tools.protoc -I./proto --python_out=./server --grpc_python_out=./server ./proto/captcha.proto

proto-go:
	# Generate Go gRPC code
	# Note: This requires 'protoc' compiler to be installed on the system.
	# sudo apt install protobuf-compiler
	PATH=$$(go env GOPATH)/bin:$$PATH protoc --go_out=./client/pb --go_opt=paths=source_relative \
	--go-grpc_out=./client/pb --go-grpc_opt=paths=source_relative \
	-I ./proto ./proto/captcha.proto

run-server:
	uv run server/main.py

run-client:
	cd client && go run main.go

clean:
	rm -f server/captcha_pb2.py server/captcha_pb2_grpc.py
	rm -f client/pb/*.go
