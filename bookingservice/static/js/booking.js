// Fungsi untuk menangani pemilihan tiket
function selectTicket(element, ticketId, availableSeats) {
    if (!element || !element.classList) {
        console.error('Element tidak valid');
        return;
    }

    const radio = element.querySelector('input[type="radio"]');
    if (radio) {
        radio.checked = true;
        window.ticketsData = window.ticketsData || [];
        const ticket = window.ticketsData.find(t => t.id === parseInt(ticketId, 10));
        if (ticket) {
            ticket.available_seats = parseInt(availableSeats, 10);
        }
    }

    // Update input jumlah kursi
    const seatCountInput = document.getElementById('seat_count_input');
    if (seatCountInput) {
        seatCountInput.max = parseInt(availableSeats, 10);
        seatCountInput.min = 1;
        seatCountInput.value = Math.min(parseInt(seatCountInput.value, 10), parseInt(availableSeats, 10));
        seatCountInput.value = Math.max(parseInt(seatCountInput.value, 10), 1);
        seatCountInput.disabled = parseInt(availableSeats, 10) <= 0;
    }

    // Update display available seats
    const availableSeatsDisplay = document.getElementById('availableSeatsDisplay');
    if (availableSeatsDisplay) {
        availableSeatsDisplay.textContent = `Kursi tersedia: ${availableSeats}`;
    }
}
}
    if (preBookingForm) {
        preBookingForm.addEventListener('submit', function(event) {
            event.preventDefault();
            
            const customerNameInput = document.getElementById('customer_name_input');
            const selectedTicketRadio = document.querySelector('input[name="selected_ticket_id_radio"]:checked');
            const numSeatsSelectionInput = document.getElementById('num_seats_selection_input');
            const errorMessageDiv = document.getElementById('preBookingErrorMessage');
            
            if (!customerNameInput || !selectedTicketRadio || !numSeatsSelectionInput) {
                console.error('Missing form elements');
                errorMessageDiv.textContent = 'Tidak dapat menemukan beberapa elemen form yang diperlukan.';
                errorMessageDiv.classList.add('show');
                return;
            }
            
            errorMessageDiv.textContent = '';
            errorMessageDiv.classList.remove('show');

            // Validasi nama pelanggan
            const customerName = customerNameInput.value.trim();
            if (!customerName) {
                errorMessageDiv.textContent = 'Nama pelanggan harus diisi.';
                errorMessageDiv.classList.add('show');
                return;
            }

            // Validasi tiket yang dipilih
            const ticketId = parseInt(selectedTicketRadio.value, 10);
            if (isNaN(ticketId) || ticketId <= 0) {
                errorMessageDiv.textContent = 'ID tiket tidak valid.';
                errorMessageDiv.classList.add('show');
                return;
            }

            // Validasi jumlah kursi
            const requestedSeats = parseInt(numSeatsSelectionInput.value, 10);
            if (isNaN(requestedSeats) || requestedSeats <= 0) {
                errorMessageDiv.textContent = 'Jumlah kursi harus lebih dari 0.';
                errorMessageDiv.classList.add('show');
                return;
            }

            // Redirect ke halaman pemilihan kursi
            const bookingUrl = "/booking/ticket/" + ticketId + "/select_seats?num_seats=" + requestedSeats + "&customer_name=" + encodeURIComponent(customerName);
            console.log('Final URL:', bookingUrl);
            console.log('Ticket ID:', ticketId);
            console.log('Requested seats:', requestedSeats);
            console.log('Customer name:', customerName);
            window.location.href = bookingUrl;
            return false;  // Pastikan form tidak di-submit secara normal
        });
    }
});
