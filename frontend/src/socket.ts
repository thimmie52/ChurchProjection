/** A WebSocket that keeps reconnecting. The returned send() gives false when offline. */
export function connect(path: string, onMessage: (message: any) => void, onStatus: (up: boolean) => void = () => {}) {
  let socket: WebSocket;
  let wait = 500;
  const open = () => {
    socket = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}${path}`);
    socket.onopen = () => { wait = 500; onStatus(true); };
    socket.onmessage = (event) => onMessage(JSON.parse(event.data));
    socket.onclose = () => {
      onStatus(false);
      setTimeout(open, wait);
      wait = Math.min(wait * 1.6, 5000);
    };
  };
  open();
  return (message: unknown) => {
    if (socket.readyState !== WebSocket.OPEN) return false;
    socket.send(JSON.stringify(message));
    return true;
  };
}
