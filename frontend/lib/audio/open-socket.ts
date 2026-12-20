export function openSocket(url: string, createSocket: (url: string) => WebSocket): Promise<WebSocket> {
  const socket = createSocket(url);
  socket.binaryType = "arraybuffer";
  return new Promise((resolve, reject) => {
    socket.onopen = () => resolve(socket);
    socket.onerror = () => reject(new Error("Call connection failed"));
    socket.onclose = () => reject(new Error("Call connection closed"));
  });
}
