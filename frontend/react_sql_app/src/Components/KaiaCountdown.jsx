import React from "react";

const KaiaCountdown = () => {
  return (
    <div
      style={{
        width: "100%",
        height: "calc(100vh - 100px)",
        overflow: "hidden",
      }}
    >
      <iframe
        src="/kaia_countdown.html"
        title="Kaia Countdown"
        style={{
          width: "100%",
          height: "100%",
          border: "none",
        }}
      />
    </div>
  );
};

export default KaiaCountdown;
